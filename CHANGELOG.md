# Changelog

Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) ; versions : [Semantic Versioning](https://semver.org/lang/fr/).

## [0.3.0] — 2026-12-10

### Ajouté
- ADR alignés sur la liste du cours : monitoring des métriques (0008), des traces (0009), des logs (0010) et de la performance du modèle (0011) ; estimation des coûts (0012) ; données personnelles (0013) ; option « autre source » dans l'ADR-0006.

### Supprimé
- ADR hors liste du cours (automatisation du déploiement, réentraînement par Airflow, temps réel) : ces choix restent décrits dans [docs/ci-cd.md](docs/ci-cd.md) et [docs/architecture.md](docs/architecture.md).

### Modifié
- ADR alignés sur les 13 décisions du cours : l'ancien ADR de monitoring (0010) devient l'ADR-0008 (métriques).

## [0.2.0] — 2026-12-08

### Ajouté
- **Réentraînement par lot** orchestré par Airflow, déclenché par le volume de nouvelles commandes.
- **Temps réel** : flux SSE `GET /stream/express` et page `/logisticien` (liste en direct, notifications du navigateur), alimentés par MongoDB et `POST /predict`.
- **Monitoring** : `GET /metrics` (service, modèle, comportement, flux) et `GET /model` (model card) ; Prometheus avec règles d'alerte, Grafana provisionné, exporter MongoDB (ADR-0008).
- **CI** sur chaque PR : ruff, pytest, contrôle ETL et smoke test Docker Compose de bout en bout, hadolint, scan Trivy ; Dependabot.
- **CD** : images `prod` et `train` versionnées sur ghcr.io, déploiement SSH avec approbation et rollback automatique.
- Documentation : architecture des composants, CI/CD, budget, RGPD, nouvel ADR de monitoring, index des ADR, modèle de PR, CHANGELOG.
- RGPD : index TTL de conservation (3 ans) sur les commandes ; compte MongoDB de supervision sans accès aux documents.

### Modifié
- Image `prod` sans MLflow : **388 Mo** au lieu de ~800 Mo. Nouvelle image `train` pour le job d'entraînement.
- Dépôt de modèle choisi par configuration (`MODEL_PATH`), model card persistée ; docstrings et typage.
- CONTRIBUTING aligné sur GitFlow ; ADR renumérotés, statuts mis à jour.

### Corrigé
- MongoDB (prod) ne redémarrait pas sur un volume existant : il tourne désormais en non-root, sans capacité.
- Une clé vide dans `.env` faisait échouer la configuration au lieu de prendre la valeur par défaut.
- `dnspython` passe en 2.9.2 (2 CVE HIGH) ; les dépendances transitives de l'API sont épinglées.

## [0.1.0]

### Ajouté
- API FastAPI, CLI, entraînement MLflow, image Docker multi-stage rootless, publication sur ghcr.io depuis la branche release.
- Lecture des commandes dans MongoDB (ADR-0006), environnements Compose de test et de prod.
