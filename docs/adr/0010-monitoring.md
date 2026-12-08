# ADR-0010 — Monitoring du système : Prometheus + Grafana, métriques de service et de modèle

**Statut :** Accepté
**Date :** 08/12/2026

## Contexte

Les healthchecks Docker disent si un conteneur est vivant, pas si le **système** fonctionne. Il faut savoir, à tout moment :

- **service** : l'API répond-elle, à quelle latence et avec quel taux d'erreurs ?
- **modèle** : un modèle est-il chargé, lequel, de quand date-t-il, avec quelles métriques de validation ? Ses décisions dérivent-elles ?
- **données** : la base analytique est-elle joignable et se remplit-elle ?

L'ADR-0004 vise Azure Monitor pour la phase managée. La phase actuelle (ADR-0008) tourne sur une VM.

## Options considérées

* **Option A. Logs seulement** (`docker compose logs`)
  * **Inconvénients :** ni tendance, ni seuil, ni alerte. On découvre les incidents par les utilisateurs.
* **Option B. Prometheus + Grafana auto-hébergés**
  * **Avantages :** standard ouvert, sans coût de licence ([budget](../budget.md)). La configuration est versionnée dans le dépôt (règles d'alerte, tableau de bord provisionné) et les données restent sur la VM (RGPD).
  * **Inconvénients :** deux conteneurs de plus à maintenir, pas d'astreinte native (il faudrait Alertmanager).
* **Option C. Azure Monitor / Application Insights**
  * **Avantages :** managé, corrélé aux autres services Azure.
  * **Inconvénients :** facturé à l'ingestion, nécessite Azure, peu adapté aux métriques métier du modèle sans instrumentation spécifique.

## Décision

**Option B** ([docker-compose.monitoring.yml](../../docker-compose.monitoring.yml)). L'API expose `GET /metrics` au format Prometheus ([api/monitoring.py](../../src/livraison_express_lite/api/monitoring.py)) :

| Famille | Métriques |
|---|---|
| Service | `http_requests_total{method,route,status}`, `http_request_duration_seconds` (histogramme), CPU / mémoire du processus |
| Modèle en service | `model_loaded`, `model_info{version}`, `model_trained_timestamp_seconds`, `model_validation_metric{metric}` (lus dans `model_card.json`) |
| Comportement | `predictions_total{decision}`, `prediction_probability` (histogramme : dérive) |
| Temps réel | `express_stream_subscribers`, `express_notifications_total` |
| Données | `mongodb_up`, connexions, volume de `orders` (via `mongodb-exporter`, compte `clusterMonitor` uniquement) |

Les règles d'alerte sont dans [monitoring/prometheus/alerts.yml](../../monitoring/prometheus/alerts.yml) : API indisponible, modèle non chargé, p95 au-dessus de 500 ms, plus de 5 % de 5xx, MongoDB indisponible, modèle de plus de 7 jours, ROC AUC sous 0,75, et **dérive** de la part de décisions express (1 h contre 24 h, plus de 15 points).

## Conséquences

* **Cardinalité maîtrisée.** Les métriques sont étiquetées par **gabarit de route**, jamais par URL ni par identifiant de commande. Aucune donnée personnelle dans Prometheus.
* **Interfaces locales.** Grafana et Prometheus sont publiés sur `127.0.0.1` uniquement : l'accès distant passe par un tunnel SSH ou un reverse proxy authentifié.
* **Dérive sans étiquettes.** La surveillance de la distribution des sorties donne une alerte précoce, mais ne mesure pas la vraie performance. Pour cela, il faudra rapprocher les décisions des livraisons réelles (étiquettes de l'ERP).
* **Astreinte.** Ajouter Alertmanager (e-mail ou Teams) est l'étape suivante. Sur Container Apps, ces métriques sont reprises telles quelles par Azure Monitor (collecte Prometheus managée).
