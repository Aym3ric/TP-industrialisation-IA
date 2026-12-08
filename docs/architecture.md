# Architecture du système : composants, flux et déploiement

Vue d'ensemble de **tous les composants** (API, bases de données, orchestrateur, supervision, CI/CD) et de leurs échanges. L'architecture interne du code Python (couches, entités, pipeline scikit-learn) est décrite dans [ARCHITECTURE-livraison-express-lite.md](../ARCHITECTURE-livraison-express-lite.md). Chaque choix renvoie à son ADR ([index](adr/README.md)).

## 1. Composants

```mermaid
flowchart LR
    subgraph SI["Système d'information existant"]
        ERP["ERP Pro 2015"] <-->|temps réel| PG[("PostgreSQL<br/>base de production")]
        PG -->|ETL unilatéral| MDB[("MongoDB<br/>base analytique<br/>livraison_express.orders")]
    end

    subgraph APP["Livraison Express Lite"]
        TRAIN["Job train<br/>image train · MLflow"]
        VOL[("volume models<br/>.joblib + model_card.json")]
        API["API FastAPI<br/>image prod<br/>/predict · /model · /metrics<br/>/stream/express · /logisticien"]
        ML[("volume mlruns<br/>suivi MLflow")]
    end

    subgraph ORCH["Orchestration (batch)"]
        AF["Airflow<br/>DAG retrain_express_model"]
        AFDB[("PostgreSQL Airflow")]
        PROXY["docker-socket-proxy<br/>API conteneurs seulement"]
    end

    subgraph MON["Supervision"]
        PROM["Prometheus<br/>+ règles d'alerte"]
        EXP["mongodb-exporter"]
        GRAF["Grafana"]
    end

    CLIENTS["Systèmes appelants<br/>(site, ERP)"] -->|POST /predict| API
    LOG["Logisticien<br/>navigateur"] -->|SSE| API

    MDB -->|lecture lot| TRAIN
    TRAIN --> VOL
    TRAIN --> ML
    VOL -->|chargé au démarrage| API
    MDB -->|lecture incrémentale _id| API

    AF -->|compte les commandes| MDB
    AF --> AFDB
    AF -->|start train / restart api| PROXY

    PROM -->|scrape /metrics| API
    PROM --> EXP --> MDB
    GRAF --> PROM

    GHCR[("ghcr.io<br/>images prod + train")] -. pull .-> API
    GHCR -. pull .-> TRAIN
```

| Composant | Rôle | Image / technologie | ADR |
|---|---|---|---|
| ERP + PostgreSQL | source de vérité des commandes (hors périmètre, simulés en démo) | `erp/` (simulateur) | [0006](adr/0006-source-de-donnees-des-commandes.md) |
| MongoDB | base analytique alimentée par l'ETL ; **seule** source de l'application | `mongo:8` | [0001](adr/0001-stockage-commandes.md), [0006](adr/0006-source-de-donnees-des-commandes.md) |
| Job `train` | lit MongoDB, entraîne, écrit l'artefact et la model card, trace dans MLflow | `livraison-express-lite-train` | [0002](adr/0002-stockage-artefacts-modele.md) |
| API | charge le modèle **une fois** au démarrage ; prédiction, model card, métriques, flux temps réel | `livraison-express-lite` (sans MLflow) | [0003](adr/0003-plateforme-deploiement.md), [0014](adr/0014-temps-reel-sse.md) |
| Airflow | réentraîne quand MongoDB a reçu assez de nouvelles commandes, puis recharge l'API | `apache/airflow:2.10.5` | [0013](adr/0013-orchestration-batch-airflow.md) |
| Prometheus, Grafana, exporter | métriques, alertes, tableau de bord | `prom/prometheus`, `grafana/grafana`, `percona/mongodb_exporter` | [0008](adr/0008-monitoring-metriques.md) à [0011](adr/0011-monitoring-performance-ml.md) |
| ghcr.io | registre des images publiées par la CI | GitHub Container Registry | [0012](adr/0012-automatisation-deploiement.md) |
| GitHub Actions | CI (lint, tests, ETL, scan) et CD (publication, déploiement) | `.github/workflows/` | [0012](adr/0012-automatisation-deploiement.md), [ci-cd](ci-cd.md) |

## 2. Les trois flux

### Service : prédiction à la demande

```mermaid
sequenceDiagram
    participant C as Système appelant
    participant A as API
    participant M as Modèle (en mémoire)
    participant B as Broadcaster
    C->>A: POST /predict (commande JSON)
    A->>A: validation pydantic (422 si invalide)
    A->>M: predict_proba
    M-->>A: probabilité
    A->>A: décision = probabilité ≥ seuil · métriques
    opt éligible
        A->>B: événement express (source api)
    end
    A-->>C: décision, probabilité, model_version, horodatage
```

### Lot : réentraînement (Airflow)

```mermaid
sequenceDiagram
    participant AF as Airflow
    participant DB as MongoDB
    participant T as Job train
    participant V as Volume models
    participant A as API
    AF->>DB: count_documents (toutes les heures)
    alt moins de 500 nouvelles commandes
        AF-->>AF: arrêt (skipped)
    else assez de nouvelles commandes
        AF->>T: start (via docker-socket-proxy)
        T->>DB: lecture + validation des documents
        T->>V: .joblib + metrics.json + model_card.json
        AF->>A: restart puis attente du healthcheck
        A->>V: chargement du nouveau modèle
    end
```

### Temps réel : notification du logisticien

```mermaid
sequenceDiagram
    participant ETL as ETL / ERP
    participant DB as MongoDB
    participant W as ExpressWatcher (API)
    participant B as Broadcaster
    participant L as Logisticien (/logisticien)
    L->>B: GET /stream/express (SSE, abonnement)
    ETL->>DB: insertion d'une commande
    loop toutes les 2 s
        W->>DB: find _id > dernière position
        W->>W: prédiction
    end
    W->>B: commande express
    B-->>L: event: express (zone, distance, probabilité…)
    L->>L: ligne en direct + notification navigateur
```

## 3. Vue de déploiement

```mermaid
flowchart TB
    subgraph VM["VM de production (Azure France Central) · Docker Compose"]
        direction TB
        subgraph NET["réseau Compose interne (rien n'est publié par défaut)"]
            api["api :8000"]
            mongodb["mongodb :27017"]
            train["train (ponctuel)"]
            af["airflow-scheduler / webserver :8080"]
            afdb["airflow-db :5432"]
            proxy["docker-proxy :2375"]
            prom["prometheus :9090"]
            graf["grafana :3000"]
            exp["mongodb-exporter :9216"]
        end
        lo["127.0.0.1 uniquement :<br/>8000 API · 8080 Airflow · 3000 Grafana · 9090 Prometheus"]
        rp["reverse proxy TLS (à ajouter)<br/>authentification"]
    end
    users["Utilisateurs"] -->|HTTPS| rp --> lo
    ops["Exploitants"] -->|tunnel SSH| lo
    gha["GitHub Actions"] -->|SSH, clé dédiée| VM
```

| Fichier Compose | Contenu | Usage |
|---|---|---|
| [docker-compose.test.yml](../docker-compose.test.yml) | MongoDB éphémère, `seed`, `etl-check`, `train`, `api`, `smoke-test` | CI et poste local |
| [docker-compose.prod.yml](../docker-compose.prod.yml) | MongoDB authentifiée et persistante, `train`, `api` (+ profil `erp-simulation`) | production |
| [docker-compose.airflow.yml](../docker-compose.airflow.yml) | Airflow, sa base, le proxy Docker | surcouche de la prod |
| [docker-compose.monitoring.yml](../docker-compose.monitoring.yml) | Prometheus, Grafana, exporter MongoDB | surcouche de la prod |
| [docker-compose.yml](../docker-compose.yml) | démo tout-en-un avec le simulateur ERP | découverte locale |

## 4. Séparation des environnements dans le code

Le code ne connaît que des **abstractions**. Les implémentations sont choisies par configuration, dans les fabriques de [core.py](../src/livraison_express_lite/core/core.py) :

| Abstraction | `local` / tests | `test` / `prod` | Variable |
|---|---|---|---|
| `OrderRepository` | `InMemoryOrderRepository` (données générées) | `MongoOrderRepository` | `ORDER_REPOSITORY_URL` (`memory://`, `mongodb://…`) |
| `OrderFeed` | aucun (seul `POST /predict` alimente le flux) | `MongoOrderFeed` | `ORDER_REPOSITORY_URL` |
| `ModelRepository` | `FileModelRepository` (dossier local) | `FileModelRepository` (volume `models`) | `MODEL_PATH` (chemin ou `file://`) |

Changer de base de données ou de stockage du modèle se fait en **ajoutant une implémentation** et une ligne dans une fabrique : ni l'API, ni le service de prédiction, ni les tests de l'API ne changent.
