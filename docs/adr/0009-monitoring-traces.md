# ADR-0009 — Solution de monitoring (traces) : OpenTelemetry, backend Grafana Tempo

**Statut :** Accepté — mise en œuvre planifiée (non encore instrumenté ; voir « Mise en œuvre »)
**Date :** 08/12/2026

Série observabilité : [métriques](0008-monitoring-metriques.md), **traces** (cet ADR), [logs](0010-monitoring-logs.md), [performance du modèle](0011-monitoring-performance-ml.md).

## Contexte

Les métriques ([ADR-0008](0008-monitoring-metriques.md)) disent **qu'**une requête est lente ou en erreur ; une trace dit **où** le temps est passé, étape par étape, pour une requête précise. Aujourd'hui, le chemin d'une requête est court :

| Parcours | Étapes |
|---|---|
| `POST /predict` | middleware → validation Pydantic → pipeline scikit-learn (en mémoire) → publication sur le flux temps réel |
| Flux temps réel | `ExpressWatcher` → lecture MongoDB (`_id > position`) → prédiction → diffusion SSE |
| Réentraînement | DAG Airflow → conteneur `train` → lecture MongoDB → entraînement → écriture de l'artefact → redémarrage de l'API |

Il n'y a qu'**un service** sur le chemin synchrone : un histogramme de latence par route suffit à détecter un problème, mais pas à le localiser (validation, modèle, MongoDB ?). Le besoin grandira avec la cible managée (API Management devant l'API, plusieurs répliques, ADR-0003 à 0005) et avec l'historisation des prédictions (écriture MongoDB sur le chemin de `/predict`).

Contraintes : ne pas enfermer l'instrumentation chez un fournisseur (la cible est Azure, la phase actuelle une VM), rester dans Grafana déjà déployé, ne mettre **aucune donnée de commande** dans les traces (RGPD, [rgpd.md](../rgpd.md)).

## Options considérées

* **Option A. Pas de traces** : métriques + logs
  * **Avantage :** rien à ajouter ; suffisant tant qu'il n'y a qu'un service.
  * **Inconvénients :** impossible de décomposer une requête lente ; aucun lien entre une alerte de latence et les logs de la requête concernée.
* **Option B. Identifiant de corrélation** (`X-Request-ID` généré par le middleware, renvoyé au client et écrit dans chaque log)
  * **Avantages :** quelques lignes de code, aucune infrastructure ; relie une réclamation client aux logs.
  * **Inconvénients :** pas de durée par étape, pas de vue d'ensemble, propagation à la main entre services.
* **Option C. OpenTelemetry + Grafana Tempo**
  * **Avantages :** standard ouvert (CNCF) et neutre vis-à-vis du fournisseur : le même code exporte vers Tempo, Jaeger ou Azure Application Insights. Instrumentation automatique de FastAPI et PyMongo ; propagation W3C `traceparent` entre services. Tempo s'ajoute comme source de données au Grafana existant, avec navigation métrique → trace (exemplars) → logs.
  * **Inconvénients :** un collecteur et un Tempo de plus (~300 Mo de RAM), dépendances Python supplémentaires dans l'image (~5 Mo), échantillonnage à régler.
* **Option D. Jaeger**
  * **Avantages :** interface de traces dédiée et mature, compatible OpenTelemetry.
  * **Inconvénients :** une interface de plus à côté de Grafana, sans corrélation native avec les métriques Prometheus.
* **Option E. Azure Application Insights**
  * **Avantages :** managé, carte d'application automatique.
  * **Inconvénients :** n'existe pas dans la phase actuelle (VM), facturé à l'ingestion.

## Décision

**Option C**, avec l'option B comme premier pas :

1. **OpenTelemetry** est le standard d'instrumentation : SDK Python + `opentelemetry-instrumentation-fastapi` et `-pymongo` dans l'image `prod` ; un span manuel autour de la prédiction (`model.predict`, attribut `model.version`) et de la lecture du flux.
2. L'API exporte en **OTLP** vers un **OpenTelemetry Collector**, qui transmet à **Grafana Tempo** (stockage local, rétention 7 jours). Les deux services rejoignent la surcouche [docker-compose.monitoring.yml](../../docker-compose.monitoring.yml) ; Tempo est provisionné comme source de données Grafana.
3. **Échantillonnage** : 100 % en dev et test ; en production, 10 % des traces plus **toutes** les traces en erreur ou de plus de 500 ms (tail sampling dans le collecteur).
4. **Corrélation** : le `trace_id` est écrit dans chaque log ([ADR-0010](0010-monitoring-logs.md)) et renvoyé dans l'en-tête `traceparent` ; l'histogramme `http_request_duration_seconds` porte des exemplars pour passer d'un pic de latence à une trace.
5. **Confidentialité** : seuls des attributs techniques (route, statut, durée, version du modèle, nombre de documents lus) ; jamais le corps de la requête ni les caractéristiques d'une commande.

Pour la cible managée, il suffit de changer l'exporteur (Azure Monitor OpenTelemetry Distro) : le code instrumenté ne change pas.

## Mise en œuvre

Rien n'est encore instrumenté. Ordre prévu :

1. `X-Request-ID` (option B) dans le middleware de [api/monitoring.py](../../src/livraison_express_lite/api/monitoring.py) et dans le format de log ;
2. SDK OpenTelemetry et instrumentation automatique, activés par `OTEL_EXPORTER_OTLP_ENDPOINT` (désactivés si la variable est vide, ce qui garde les tests sans dépendance réseau) ;
3. collecteur + Tempo dans la surcouche monitoring, test du smoke test sur la présence d'une trace.

## Conséquences

* **Coût faible tant que le système est simple** : une seule dépendance applicative et deux conteneurs ; l'investissement prend sa valeur avec la cible multi-services.
* **Taille de l'image** : `opentelemetry-api` est déjà présent (dépendance transitive) ; le SDK et les instrumentations ajoutent environ 5 Mo à l'image `prod` (388 Mo aujourd'hui).
* **Traces incomplètes par construction** : avec 10 % d'échantillonnage, une requête lente isolée peut manquer ; le tail sampling garde au moins toutes les erreurs et les requêtes lentes.
* **Airflow** : le DAG n'est pas tracé de bout en bout ; ses exécutions restent suivies dans l'interface Airflow et par l'alerte `ModeleTropAncien`.
