# ADR-0013 — Réentraînement par lot orchestré par Airflow, déclenché par le volume de données

**Statut :** Accepté
**Date :** 17/11/2026

## Contexte

Le modèle doit suivre l'évolution des commandes (nouvelles zones, saisonnalité). Réentraîner est un **traitement par lot** : lire toute la base analytique, entraîner, écrire un artefact, puis faire recharger l'API. Ce n'est pas un processus de construction : la CI/CD produit du code et des images, pas des modèles. Il faut décider **qui** déclenche ce lot, et **quand**.

## Options considérées

* **Option A. Dans la CI/CD** (un job « train » à chaque release)
  * **Inconvénients :** le modèle ne suit que le rythme des releases, pas celui des données. Les données de production seraient lues depuis GitHub, avec les secrets que cela suppose.
* **Option B. Cron système** (`crontab` + `docker compose run train`)
  * **Avantage :** trivial.
  * **Inconvénients :** pas d'historique des exécutions, pas de reprise, pas de condition « assez de nouvelles données », pas d'interface.
* **Option C. Airflow**, avec un DAG à déclenchement conditionnel
  * **Avantages :** historique et logs par exécution, reprises automatiques et interface de supervision. La condition métier s'écrit en Python, et Airflow est le standard du marché pour orchestrer des pipelines de données.
  * **Inconvénients :** quatre conteneurs de plus (scheduler, webserver, PostgreSQL, proxy Docker) et environ 2 Go de RAM.

## Décision

**Option C.** Le DAG [`retrain_express_model`](../../airflow/dags/retrain_express_model.py) tourne selon `RETRAIN_SCHEDULE` (par défaut toutes les heures) :

```text
check_new_orders ──► train ──► remember_order_count ──► reload_api
```

* `check_new_orders` (*short circuit*) compte les commandes de MongoDB. Il n'en déclenche le réentraînement qu'au-delà de `MIN_NEW_ORDERS` (500) nouvelles commandes depuis le dernier entraînement.
* `train` relance le service Compose `train` existant : Airflow ne redéfinit pas le job, qui garde son image `train`, ses volumes, ses secrets et son durcissement.
* `reload_api` redémarre l'API, qui ne charge le modèle qu'au démarrage, puis attend son healthcheck.

## Conséquences

* **Accès à Docker.** Airflow n'accède pas au socket Docker brut : il passe par `docker-socket-proxy`, limité à l'API des conteneurs et non publié.
* **Traçabilité.** Chaque réentraînement est tracé à la fois dans Airflow (exécution, durée, logs) et dans MLflow (métriques, volume `mlruns`).
* **Âge du modèle.** Si le DAG s'arrête, l'alerte `ModeleTropAncien` ([ADR-0008](0008-monitoring-metriques.md)) se déclenche au-delà de 7 jours.
* **Évolution.** La porte qualité (comparer le nouveau modèle à celui en service avant `reload_api`) est la prochaine tâche à ajouter au DAG.
