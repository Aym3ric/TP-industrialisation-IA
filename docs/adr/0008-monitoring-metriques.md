# ADR-0008 — Solution de monitoring (métriques) : Prometheus + Grafana

**Statut :** Accepté — mis en œuvre ([docker-compose.monitoring.yml](../../docker-compose.monitoring.yml), [api/monitoring.py](../../src/livraison_express_lite/api/monitoring.py))
**Date :** 08/12/2026

Cet ADR ouvre une série de quatre sur l'observabilité : **métriques** (cet ADR), [traces](0009-monitoring-traces.md), [logs](0010-monitoring-logs.md) et [performance du modèle](0011-monitoring-performance-ml.md).

## Contexte

Les healthchecks Docker disent si un conteneur est vivant, pas si le **système** fonctionne. Il faut savoir à tout moment, par des valeurs numériques agrégées dans le temps :

- **service** : l'API répond-elle, à quel débit, à quelle latence, avec quel taux d'erreurs ?
- **modèle en service** : un modèle est-il chargé, lequel, de quand date-t-il ? (la qualité de ses décisions relève de l'[ADR-0011](0011-monitoring-performance-ml.md)) ;
- **données** : la base analytique MongoDB est-elle joignable et se remplit-elle ?
- **temps réel** : combien de logisticiens sont connectés au flux, combien de notifications partent ?

Ces mesures doivent permettre des **tendances**, des **seuils** et des **alertes**. L'ADR-0004 vise Azure Monitor pour la phase managée ; la phase actuelle ([ADR-0012](0012-automatisation-deploiement.md)) tourne sur une VM, avec un budget serré ([budget](../budget.md)).

## Options considérées

* **Option A. Pas de métriques** (healthchecks + `docker stats` + logs)
  * **Avantage :** rien à installer.
  * **Inconvénients :** ni historique, ni tendance, ni seuil, ni alerte. On découvre les incidents par les utilisateurs.
* **Option B. Prometheus + Grafana auto-hébergés**
  * **Avantages :** standard ouvert (format d'exposition repris par OpenTelemetry et Azure Monitor), sans coût de licence. La configuration est versionnée dans le dépôt (cibles, règles d'alerte, tableau de bord provisionné). Les données restent sur la VM (RGPD). Exporters existants pour MongoDB.
  * **Inconvénients :** deux conteneurs de plus à maintenir (~300 Mo de RAM), pas d'astreinte native (il faut Alertmanager), stockage local non répliqué.
* **Option C. Azure Monitor / Application Insights**
  * **Avantages :** managé, corrélé aux autres services Azure, alertes et astreinte intégrées.
  * **Inconvénients :** facturé à l'ingestion, nécessite d'être sur Azure, métriques métier du modèle à instrumenter quand même.
* **Option D. SaaS (Datadog, Grafana Cloud…)**
  * **Avantages :** rien à héberger, astreinte incluse.
  * **Inconvénients :** coût par hôte ou par série, données de production envoyées chez un tiers hors UE selon l'offre.

## Décision

**Option B.** L'API expose `GET /metrics` au format Prometheus. Prometheus collecte toutes les 15 s l'API, l'exporter MongoDB et lui-même ; Grafana affiche le tableau de bord [livraison-express.json](../../monitoring/grafana/dashboards/livraison-express.json), provisionné au démarrage.

| Famille | Métriques | Source |
|---|---|---|
| Service | `http_requests_total{method,route,status}`, `http_request_duration_seconds` (histogramme), CPU et mémoire du processus | API |
| Modèle en service | `model_loaded`, `model_info{version}`, `model_trained_timestamp_seconds` | API (`model_card.json`) |
| Comportement du modèle | `predictions_total{decision}`, `prediction_probability`, `model_validation_metric{metric}` (détail : [ADR-0011](0011-monitoring-performance-ml.md)) | API |
| Temps réel | `express_stream_subscribers`, `express_notifications_total` | API |
| Données | `mongodb_up`, connexions, nombre de documents de `orders` | `mongodb-exporter` (compte `clusterMonitor`, sans lecture des documents) |

Règles d'alerte d'exploitation ([alerts.yml](../../monitoring/prometheus/alerts.yml)) :

| Alerte | Condition |
|---|---|
| `ApiIndisponible` | la cible `api` ne répond plus depuis 1 min |
| `ModeleNonCharge` | `model_loaded == 0` depuis 2 min |
| `LatencePredictionElevee` | p95 de `/predict` > 500 ms sur 5 min |
| `TauxErreursServeur` | plus de 5 % de réponses 5xx sur 5 min |
| `MongoDBIndisponible` | `mongodb_up == 0` depuis 1 min |

Les alertes sur la qualité du modèle (`ModeleTropAncien`, `QualiteModeleInsuffisante`, `DeriveDecisionsExpress`) sont décrites dans l'[ADR-0011](0011-monitoring-performance-ml.md).

## Conséquences

* **Cardinalité maîtrisée.** Les métriques sont étiquetées par **gabarit de route**, jamais par URL ni par identifiant de commande. Aucune donnée personnelle dans Prometheus.
* **Interfaces locales.** Grafana et Prometheus sont publiés sur `127.0.0.1` uniquement : l'accès distant passe par un tunnel SSH ou un reverse proxy authentifié. `/metrics` n'est pas protégé : à filtrer au reverse proxy en production.
* **Rétention.** 15 jours dans Prometheus (`--storage.tsdb.retention.time`) : suffisant pour comparer une semaine à la précédente, pas pour un historique annuel.
* **Astreinte.** Les alertes s'affichent dans Prometheus et Grafana mais ne préviennent personne : ajouter Alertmanager (e-mail ou Teams) est l'étape suivante.
* **Portabilité.** Sur Container Apps (cible ADR-0004), ces métriques sont reprises telles quelles par Azure Monitor (collecte Prometheus managée) : l'instrumentation ne change pas.
