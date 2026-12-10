# Livraison Express Lite

[![CI](https://github.com/Aym3ric/TP-industrialisation-IA/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/Aym3ric/TP-industrialisation-IA/actions/workflows/ci.yml)
[![Release](https://github.com/Aym3ric/TP-industrialisation-IA/actions/workflows/release.yml/badge.svg)](https://github.com/Aym3ric/TP-industrialisation-IA/actions/workflows/release.yml)

Prédiction de l'éligibilité d'une commande à la **livraison express**, à partir de ses caractéristiques (distance, poids, météo, zone, capacité du transporteur, etc.).

Ce projet transforme un prototype de notebook en application prête pour la production. Il comprend :

- un job d'entraînement sur la base analytique MongoDB, orchestré par Airflow ;
- un modèle persisté ;
- une API HTTP et une CLI ;
- un flux temps réel pour les logisticiens ;
- la supervision avec Prometheus et Grafana ;
- une CI/CD complète jusqu'au déploiement.

---

## Sommaire

- [Documentation](#documentation)
- [Fonctionnalités](#fonctionnalités)
- [Prérequis et versions](#prérequis-et-versions)
- [Démarrage rapide](#démarrage-rapide)
- [Installation locale (sans Docker)](#installation-locale-sans-docker)
- [Configuration](#configuration)
- [Utilisation de la CLI](#utilisation-de-la-cli)
- [Docker](#docker)
- [API HTTP](#api-http)
- [Temps réel : interface du logisticien](#temps-réel--interface-du-logisticien)
- [Supervision](#supervision)
- [CI/CD](#cicd)
- [Structure du projet](#structure-du-projet)
- [Qualité du code](#qualité-du-code)
- [Limites connues](#limites-connues)
- [Contribuer](#contribuer) · [Sécurité](#sécurité) · [Licence](#licence)

---

## Documentation

| Document | Contenu |
|---|---|
| [docs/architecture.md](docs/architecture.md) | **schéma des composants** (API, MongoDB, Airflow, monitoring, CI/CD), flux de données, vue de déploiement |
| [ARCHITECTURE-livraison-express-lite.md](ARCHITECTURE-livraison-express-lite.md) | architecture du code Python : couches, entités, pipeline ML, principes Clean Code / SOLID |
| [docs/adr/](docs/adr/README.md) | les 16 décisions d'architecture : les 13 du cours (stockage, plateforme, hébergement, déploiement, base de données, sécurité, monitoring des métriques, traces, logs et performance du ML, coûts, données personnelles) et 3 complémentaires (automatisation du déploiement, batch, temps réel) |
| [docs/ci-cd.md](docs/ci-cd.md) | pipeline du poste du développeur à la production, avec schéma |
| [docs/budget.md](docs/budget.md) | estimation budgétaire (VM actuelle et cible managée), décision : [ADR-0012](docs/adr/0012-estimation-couts.md) |
| [docs/rgpd.md](docs/rgpd.md) | conformité RGPD et AI Act, durées de conservation, registre ; décision : [ADR-0013](docs/adr/0013-donnees-personnelles.md) |
| [CONTRIBUTING.md](CONTRIBUTING.md) | GitFlow, conventions de commits et de PR, environnement de développement |

## Fonctionnalités

| Usage | Entrée | Résultat |
|---|---|---|
| **Entraînement (lot)** | commandes de la base analytique MongoDB | pipeline scikit-learn, métriques (MLflow), artefact `.joblib` + model card |
| **Réentraînement orchestré** | DAG Airflow, quand MongoDB a reçu ≥ 500 nouvelles commandes | nouveau modèle, rechargement de l'API |
| **Prédiction (API)** | une commande JSON via `POST /predict` | probabilité, décision oui/non, version du modèle, horodatage |
| **Prédiction (CLI)** | un fichier JSON | même résultat, sur la sortie standard |
| **Temps réel** | nouvelles commandes MongoDB + prédictions de l'API | flux SSE `GET /stream/express` et page `/logisticien` avec notifications |
| **Supervision** | `GET /metrics`, exporter MongoDB | tableau de bord Grafana, alertes Prometheus (disponibilité, latence, dérive, âge du modèle) |

Principe clé : **entraîner et servir sont séparés**. L'API ne réentraîne jamais le modèle. Elle charge au démarrage l'artefact produit par le job d'entraînement ([ADR-0002](docs/adr/0002-stockage-artefacts-modele.md)).

## Prérequis et versions

| Outil | Version | Usage |
|---|---|---|
| Docker Engine | ≥ 24 (testé : 29.0) | toutes les exécutions conteneurisées |
| Docker Compose | **≥ 2.20** (`include`, `depends_on.required`) | environnements test / prod / Airflow / monitoring |
| Python | **3.13** (image `python:3.13-slim-bookworm`) | développement local sans Docker |
| Git | toute version récente | GitFlow |

Versions des composants : MongoDB 8, Airflow 2.10.5, Prometheus 3.5.0, Grafana 12.1.1, mongodb_exporter 0.44.0, PostgreSQL 17. Les dépendances Python sont figées dans `requirements*.txt`.

## Démarrage rapide

Toute la chaîne en une commande (MongoDB + simulateur ERP + entraînement + API) :

```bash
git clone https://github.com/Aym3ric/TP-industrialisation-IA.git
cd TP-industrialisation-IA
docker compose up --build -d

docker compose ps                                   # api : healthy = modèle chargé
curl -X POST http://127.0.0.1:8000/predict -H "Content-Type: application/json" -d @order.json
```

Puis ouvrir <http://127.0.0.1:8000/logisticien> pour voir arriver les commandes express du simulateur, et <http://127.0.0.1:8000/docs> pour la documentation interactive.

## Installation locale (sans Docker)

```bash
python -m venv .venv
# Linux / macOS
source .venv/bin/activate
# Windows (PowerShell)
.venv\Scripts\Activate.ps1

pip install -r requirements-dev.txt    # API + entraînement + outils de test
cp .env.example .env
```

| Fichier | Contenu | Image |
|---|---|---|
| `requirements.txt` | dépendances d'**exécution de l'API** (sans MLflow) | `prod` |
| `requirements-train.txt` | + MLflow et ses dépendances, pour l'**entraînement** | `train` |
| `requirements-dev.txt` | + pytest, ruff, httpx | `test` (CI) |

## Configuration

La configuration est lue depuis les variables d'environnement, puis depuis un fichier `.env` ([config.py](src/livraison_express_lite/config.py)). Une clé laissée vide prend la valeur par défaut.

| Variable | Défaut | Rôle |
|---|---|---|
| `ENVIRONMENT` | `local` | `local`, `test` ou `prod` |
| `ORDER_REPOSITORY_URL` | `memory://` | source des commandes : `memory://` (générées) ou `mongodb://…/livraison_express` ; active aussi le flux temps réel |
| `MODEL_PATH` | `notebooks/artifacts/express_delivery_model.joblib` | artefact du modèle (chemin ou `file://…`) |
| `MODEL_THRESHOLD` | `0.5` | seuil qui transforme la probabilité en décision |
| `MODEL_VERSION` | `1.0.0` | version du modèle exposée par l'API |
| `MLFLOW_MODEL_URI` | *(vide)* | URI MLflow d'un modèle (ex. `runs:/<run_id>/model`) |
| `RANDOM_SEED` | `42` | graine des données générées et du découpage train/test |
| `STREAM_ENABLED` | `true` | active la surveillance du flux de commandes |
| `STREAM_POLL_SECONDS` | `2.0` | intervalle de lecture des nouvelles commandes |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |

Les variables de l'environnement de **production** (mots de passe MongoDB, Airflow, Grafana, durée de conservation RGPD…) sont décrites dans [.env.prod.example](.env.prod.example).

> ⚠️ Ne versionnez jamais `.env` ni `.env.prod` : ils sont ignorés par Git et exclus du contexte Docker. Seuls les fichiers `*.example` documentent le contrat de configuration.

## Utilisation de la CLI

Toutes les commandes se lancent depuis la racine du dépôt. Codes de sortie : `0` en cas de succès, `1` en cas d'échec (utile en CI).

```bash
python -m src.livraison_express_lite train                        # entraîne, écrit MODEL_PATH, trace dans MLflow
python -m src.livraison_express_lite predict --file order.json     # prédiction locale (exemple : order.json)
python -m src.livraison_express_lite count                        # nombre de commandes de la source
python -m src.livraison_express_lite serve --host 127.0.0.1 --port 8000
```

## Docker

### Les images

Le [Dockerfile](Dockerfile) multi-stage produit trois images :

| Cible | Contenu | Taille mesurée |
|---|---|---|
| `test` | dépendances complètes ; rejoue `ruff`, `pytest`, un entraînement et une prédiction de fumée. Si une étape échoue, **aucune image n'est produite** | ~1,9 Go (jamais publiée) |
| `prod` (défaut) | l'**API** : venv d'exécution nettoyé (sans MLflow, pip ni suites de tests), code, modèle de référence | **388 Mo** (contre ~800 Mo avant la séparation de MLflow) |
| `train` | le **job d'entraînement** : API + MLflow | ~810 Mo |

| Mesure | Détail |
|---|---|
| **Optimisation** | multi-stage, base `slim`, `.dockerignore`, couche de dépendances en cache, MLflow hors de l'image API, suites de tests des bibliothèques et `pip` retirés |
| **Rootless** | utilisateur `app` (UID 10001), sans shell ni répertoire personnel ; code en lecture seule (propriété de root) |
| **Image de base à jour** | `apt-get upgrade` au build ; scan **Trivy** en CI (0 vulnérabilité HIGH/CRITICAL corrigeable à ce jour) ; **hadolint** ; Dependabot hebdomadaire |
| **Secrets** | aucun `.env` dans l'image ; configuration injectée à l'exécution (`environment:`) |
| **Ports** | seul `8000` est exposé, publié sur `127.0.0.1` |
| **Durcissement (Compose)** | système de fichiers en lecture seule, `cap_drop: ALL`, `no-new-privileges`, limites CPU / mémoire, rotation des logs |
| **Supervision** | `HEALTHCHECK` sur `/health/ready` (modèle chargé) |

### Environnements

| | Test ([docker-compose.test.yml](docker-compose.test.yml)) | Prod ([docker-compose.prod.yml](docker-compose.prod.yml)) |
|---|---|---|
| Données | jeu figé de 1 000 commandes ERP (`seed`), identique à chaque run | MongoDB alimentée par l'ETL (simulateur ERP via le profil `erp-simulation`) |
| Contrôles | **`etl-check`** (contrat de données, étiquettes) puis **`smoke-test`** (prédictions, flux SSE, métriques) | healthchecks, redémarrage automatique |
| Persistance | aucune : MongoDB et MLflow en mémoire | volumes nommés (base, modèle, suivi MLflow) |
| MongoDB | sans authentification, non publiée | **non-root** (UID 999, aucune capacité), authentification, compte applicatif limité, compte de supervision, **TTL RGPD**, non publiée |
| Secrets | aucun | `.env.prod` obligatoire (copie de [.env.prod.example](.env.prod.example)) |
| API | `127.0.0.1:8001`, `LOG_LEVEL=DEBUG` | `127.0.0.1:8000`, `LOG_LEVEL=INFO` |

```bash
# Test : code retour 0 si toute la chaîne fonctionne, puis nettoyage
docker compose -f docker-compose.test.yml build
docker compose -f docker-compose.test.yml run --rm smoke-test
docker compose -f docker-compose.test.yml down -v

# Prod (définir les mots de passe dans .env.prod)
cp .env.prod.example .env.prod
docker compose --env-file .env.prod -f docker-compose.prod.yml up --build -d

# Prod complète : + simulateur ERP, + Airflow, + supervision
docker compose --env-file .env.prod \
  -f docker-compose.prod.yml -f docker-compose.airflow.yml -f docker-compose.monitoring.yml \
  --profile erp-simulation up --build -d
```

Les environnements ont des noms de projet Compose distincts (`livraison-express-test`, `livraison-express-prod`) : leurs conteneurs, réseaux et volumes ne se mélangent pas. Si les ports 5432 ou 27017 sont déjà pris pour la démo [docker-compose.yml](docker-compose.yml) : `POSTGRES_PORT=5433 MONGO_PORT=27018 docker compose up -d`.

### Réentraînement par lot (Airflow)

L'entraînement relève de l'exécution, pas de la construction : ce n'est pas la CI/CD qui réentraîne, c'est un orchestrateur ([ADR-0015](docs/adr/0015-orchestration-batch-airflow.md)). Le DAG [retrain_express_model](airflow/dags/retrain_express_model.py) tourne selon `RETRAIN_SCHEDULE` (toutes les heures par défaut) :

```text
check_new_orders ──► train ──► remember_order_count ──► reload_api
```

1. **check_new_orders** compte les commandes dans MongoDB. S'il y en a moins de `MIN_NEW_ORDERS` (500) nouvelles depuis le dernier entraînement, le run s'arrête.
2. **train** relance le service `train` de Compose, avec son image, ses volumes, ses secrets et son durcissement.
3. **remember_order_count** mémorise le volume utilisé (Variable Airflow `orders_at_last_training`).
4. **reload_api** redémarre l'API, puis attend qu'elle soit de nouveau saine.

Interface : <http://127.0.0.1:8080>. Airflow n'accède pas au socket Docker : il passe par `docker-socket-proxy`, limité à l'API des conteneurs et non publié. Pour un réentraînement manuel : `docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm train && docker compose … restart api`.

## API HTTP

| Endpoint | Méthode | Description | Erreur possible |
|---|---|---|---|
| `/health` | `GET` | le processus est vivant (*liveness*) | — |
| `/health/ready` | `GET` | le modèle est chargé (*readiness*) | `503` si modèle absent |
| `/predict` | `POST` | prédit l'éligibilité d'une commande | `503` si modèle absent, `422` si payload invalide |
| `/model` | `GET` | model card du modèle en service : version, date, seuil, métriques | `503` si absente |
| `/stream/express` | `GET` | flux Server-Sent Events des commandes express | — |
| `/logisticien` | `GET` | interface web du logisticien | — |
| `/metrics` | `GET` | métriques Prometheus | — |

```bash
curl -X POST http://127.0.0.1:8000/predict -H "Content-Type: application/json" -d @order.json
```

```json
{
  "express_eligible": true,
  "decision": "oui",
  "probability": 0.8734,
  "model_version": "1.0.0",
  "prediction_timestamp": "2026-10-22T15:30:00+00:00"
}
```

## Temps réel : interface du logisticien

Dès qu'une commande éligible à l'express arrive, dans MongoDB via l'ETL ou par `POST /predict`, elle est poussée aux logisticiens connectés ([ADR-0016](docs/adr/0016-temps-reel-sse.md)) :

- **page web** <http://127.0.0.1:8000/logisticien> : liste en direct, avec notifications du navigateur (bouton « Activer les notifications ») ;
- **flux brut** (scripts, intégrations) :

  ```bash
  curl -N http://127.0.0.1:8000/stream/express
  # event: express
  # data: {"order_id": "ERP-00001234", "delivery_zone": "centre", "distance_km": 3.2, "probability": 0.97, ...}
  ```

Latence : au plus `STREAM_POLL_SECONDS` (2 s) après l'arrivée dans MongoDB. L'événement ne contient que ce qui sert au logisticien : ni montant, ni type de client ([RGPD](docs/rgpd.md)).

## Supervision

[docker-compose.monitoring.yml](docker-compose.monitoring.yml) ajoute Prometheus, Grafana et un exporter MongoDB. Les choix d'observabilité sont décrits dans quatre ADR : [métriques](docs/adr/0008-monitoring-metriques.md), [traces](docs/adr/0009-monitoring-traces.md), [logs](docs/adr/0010-monitoring-logs.md) et [performance du modèle](docs/adr/0011-monitoring-performance-ml.md).

- **Grafana** <http://127.0.0.1:3000> : tableau de bord *Livraison Express — production* provisionné. Il montre l'état de l'API, du modèle et de MongoDB, les requêtes, la latence p50/p95/p99, les erreurs, les décisions, la part d'express (1 h contre 24 h), la distribution des probabilités, les métriques de validation, l'âge du modèle et le flux temps réel.
- **Prometheus** <http://127.0.0.1:9090> : métriques brutes et [alertes](monitoring/prometheus/alerts.yml). Elles couvrent l'API indisponible, le modèle non chargé, la latence, les 5xx, MongoDB indisponible, un modèle de plus de 7 jours, une ROC AUC sous 0,75 et la dérive des décisions.

Prérequis : `MONGO_MONITOR_PASSWORD` et `GRAFANA_ADMIN_PASSWORD` dans `.env.prod`.

## CI/CD

| Workflow | Déclencheur | Étapes |
|---|---|---|
| [ci.yml](.github/workflows/ci.yml) | PR, push `develop` / `feature/*` / `hotfix/*` | ruff + pytest → contrôle ETL + smoke test (Compose) ‖ hadolint + build + Trivy |
| [release.yml](.github/workflows/release.yml) | push `release/*` | CI complète → images `prod` et `train` `X.Y.Z-rc.N` sur ghcr.io |
| [deploy.yml](.github/workflows/deploy.yml) | push `main` | images `X.Y.Z`, `sha-…`, `latest` → approbation → déploiement SSH avec rollback automatique |

Détails, schéma et secrets : [docs/ci-cd.md](docs/ci-cd.md).

## Structure du projet

```text
.
├── .github/
│   ├── workflows/                # ci.yml, release.yml, deploy.yml
│   ├── dependabot.yml            # mises à jour de sécurité hebdomadaires
│   └── pull_request_template.md
├── airflow/                      # image et DAG de réentraînement
├── docs/
│   ├── adr/                      # décisions d'architecture (index : README.md)
│   ├── architecture.md           # composants, flux, déploiement
│   ├── ci-cd.md · budget.md · rgpd.md
├── erp/                          # simulateur ERP (PostgreSQL → MongoDB), fourni
├── mongo/init-app-user.js        # comptes applicatif / supervision, index TTL RGPD
├── monitoring/                   # configuration Prometheus (alertes) et Grafana (tableau de bord)
├── notebooks/                    # notebook historique (ne pas modifier)
├── scripts/deploy.sh             # déploiement avec rollback (lancé par la CD)
├── src/livraison_express_lite/
│   ├── api/                      # FastAPI : endpoints, métriques, SSE, page logisticien
│   ├── core/                     # racine de composition, temps réel, apprentissage
│   ├── domain/                   # entités métier et exceptions
│   ├── infrastructure/           # contrats (dépôts, flux) et implémentations (mémoire, fichier, MongoDB)
│   ├── cli.py                    # serve / train / count / predict
│   └── config.py                 # configuration par environnement
├── tests/                        # tests unitaires (pytest)
├── Dockerfile                    # images test / prod / train
├── docker-compose*.yml           # démo, test, prod, airflow, monitoring, erp
├── requirements*.txt             # dépendances figées : API / entraînement / dev
└── .env.example · .env.prod.example
```

## Qualité du code

```bash
pip install -r requirements-dev.txt
ruff check .
pytest            # 39 tests : API, modèle, dépôts, flux temps réel, monitoring
```

Le code est documenté par des docstrings (classes, méthodes publiques) et typé. Le notebook est exclu du linting : c'est l'artefact historique du projet et il doit rester identique.

## Limites connues

- L'API et le flux temps réel n'ont **ni authentification, ni autorisation, ni rate limiting**. Ne pas les exposer publiquement sans reverse proxy authentifié ([ADR-0007](docs/adr/0007-securisation.md)).
- Le flux temps réel suppose **une seule instance** d'API. Au-delà, il faudra un bus partagé ([ADR-0016](docs/adr/0016-temps-reel-sse.md)).
- Le modèle n'a pas encore de **porte qualité automatique** avant promotion. La régression est seulement signalée par une alerte ([ADR-0014](docs/adr/0014-automatisation-deploiement.md)).
- Les étiquettes d'entraînement sont **simulées** (`domain/labeling.py`) : l'ERP ne fournit pas l'éligibilité réelle ([ADR-0006](docs/adr/0006-source-de-donnees-des-commandes.md)).
- Le déploiement actuel tourne sur une seule VM : quelques secondes d'indisponibilité à chaque mise en production.
- Ni traces distribuées ni centralisation des logs pour l'instant : les logs se lisent avec `docker compose logs` ([ADR-0009](docs/adr/0009-monitoring-traces.md), [ADR-0010](docs/adr/0010-monitoring-logs.md)).

## Contribuer

Les contributions sont les bienvenues. Lisez [CONTRIBUTING.md](CONTRIBUTING.md) (GitFlow, conventions) avant d'ouvrir une issue ou une pull request, et respectez le [Code de conduite](CODE_OF_CONDUCT.md).

## Sécurité

Pour signaler une vulnérabilité, **n'ouvrez pas d'issue publique** : suivez la procédure décrite dans [SECURITY.md](SECURITY.md).

## Licence

Distribué sous licence MIT. Voir [LICENSE](LICENSE).
