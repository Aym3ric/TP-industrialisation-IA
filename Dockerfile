# Deux images d'exécution sortent de ce fichier :
#   - prod  (cible par défaut) : l'API. Sans MLflow, sans outils de test.
#       docker build -t livraison-express-lite .
#   - train : le job d'entraînement (API + MLflow), lancé par Compose / Airflow.
#       docker build --target train -t livraison-express-lite-train .
# Et une image de vérification :
#   - test : lint + tests + entraînement de fumée. Si elle échoue, rien n'est produit.
#       docker build --target test -t livraison-express-lite:test .

ARG PYTHON_VERSION=3.13

# -----------------------------------------------------------------------------
# Stage 0 — deps : dépendances d'EXÉCUTION de l'API dans un environnement virtuel.
# Image complète : compilateurs et en-têtes disponibles si une roue manque.
# -----------------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-bookworm AS deps

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

WORKDIR /build

# Copié seul avant le code : la couche des dépendances reste en cache tant que
# requirements.txt ne change pas, même si le code change.
COPY requirements.txt .
RUN pip install -r requirements.txt

# -----------------------------------------------------------------------------
# Stage 1 — deps-train : + MLflow et ses dépendances (pyarrow, SQLAlchemy…).
# -----------------------------------------------------------------------------
FROM deps AS deps-train

COPY requirements-train.txt .
RUN pip install -r requirements-train.txt

# -----------------------------------------------------------------------------
# Stage 2 — test : dépendances de test + vérifications + entraînement du modèle.
# Si une étape échoue, le build échoue : aucune image de prod n'est produite.
# -----------------------------------------------------------------------------
FROM deps-train AS test

WORKDIR /app

COPY requirements.txt requirements-train.txt requirements-dev.txt ./
RUN pip install -r requirements-dev.txt

# Tout le contexte filtré par .dockerignore : code, tests, order.json.
COPY . .

ENV MODEL_PATH=/app/models/express_delivery_model.joblib \
    MLFLOW_TRACKING_URI=sqlite:////tmp/mlflow.db

# Lint et tests unitaires.
RUN ruff check --no-cache . \
 && pytest -q -p no:cacheprovider

# Entraînement (graine fixe : reproductible) puis test de fumée de la prédiction.
RUN python -m src.livraison_express_lite train \
 && python -m src.livraison_express_lite predict --file order.json

# -----------------------------------------------------------------------------
# Stage 3 — slim-venv / slim-venv-train : venv nettoyés de ce qui ne sert pas à
# l'exécution. Fait dans des stages à part : les fichiers supprimés n'existent dans
# aucune couche des images finales (un `rm` dans l'image finale ne la réduirait pas).
# -----------------------------------------------------------------------------
# Suites de tests embarquées par les bibliothèques et outils d'installation : inutiles
# en production, et pip serait une porte d'entrée pour installer des paquets dans un
# conteneur compromis. (Pas les dossiers `testing` : numpy importe numpy.testing.)
FROM deps AS slim-venv
RUN find /opt/venv -depth -type d -name tests -path '*/site-packages/*' -exec rm -rf {} + \
 && pip uninstall -y pip setuptools wheel 2>/dev/null; \
    rm -f /opt/venv/bin/pip*

FROM deps-train AS slim-venv-train
RUN find /opt/venv -depth -type d -name tests -path '*/site-packages/*' -exec rm -rf {} + \
 && pip uninstall -y pip setuptools wheel 2>/dev/null; \
    rm -f /opt/venv/bin/pip*

# -----------------------------------------------------------------------------
# Stage 4 — runtime : base commune minimale, utilisateur non-root.
# -----------------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim-bookworm AS runtime

LABEL org.opencontainers.image.source="https://github.com/Aym3ric/TP-industrialisation-IA" \
      org.opencontainers.image.licenses="MIT"

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ENVIRONMENT=prod \
    MODEL_PATH=/app/models/express_delivery_model.joblib

# Rootless : un utilisateur système sans shell ni répertoire personnel.
# On retire aussi le pip de l'image de base : rien ne doit s'installer à l'exécution.
# Les mises à jour de sécurité Debian sont appliquées au build (CVE de l'image de base).
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
 && rm -rf /usr/local/bin/pip* /usr/local/lib/python*/site-packages/pip* \
 && mkdir -p /app/mlruns /var/lib/livraison/models \
 && chown app:app /app/mlruns /var/lib/livraison/models
# Seuls dossiers inscriptibles par `app` : points de montage des volumes du modèle
# entraîné et du suivi MLflow (docker-compose.yml). Un volume nommé vide reprend le
# propriétaire du dossier de l'image.

WORKDIR /app

# Le code reste la propriété de root : l'utilisateur `app` peut le lire, pas le modifier.
COPY src/ src/

# -----------------------------------------------------------------------------
# Stage 5 — train : job d'entraînement (Compose `train`, DAG Airflow). Pas de port.
# -----------------------------------------------------------------------------
FROM runtime AS train

LABEL org.opencontainers.image.title="livraison-express-lite-train" \
      org.opencontainers.image.description="Job d'entraînement du modèle d'éligibilité express"

COPY --from=slim-venv-train /opt/venv /opt/venv

USER app
CMD ["python", "-m", "src.livraison_express_lite", "train"]

# -----------------------------------------------------------------------------
# Stage 6 — prod (cible par défaut) : l'API. Ni MLflow, ni pytest, ni pip.
# -----------------------------------------------------------------------------
FROM runtime AS prod

LABEL org.opencontainers.image.title="livraison-express-lite" \
      org.opencontainers.image.description="API de prédiction d'éligibilité à la livraison express"

COPY --from=slim-venv /opt/venv /opt/venv
# Modèle de référence entraîné et vérifié dans le stage `test` : l'image fonctionne
# seule (`docker run`). En Compose, le volume `models` le remplace.
COPY --from=test /app/models/ models/

USER app

# Seul port nécessaire : l'API HTTP.
EXPOSE 8000

# Readiness : l'API répond ET le modèle est chargé. Pas de curl dans l'image slim,
# on utilise Python.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=4).status == 200 else 1)"]

# 0.0.0.0 : écouter sur l'interface du conteneur (127.0.0.1 serait injoignable de l'hôte).
CMD ["uvicorn", "src.livraison_express_lite.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
