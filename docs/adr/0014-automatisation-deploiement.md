# ADR-0014 — Automatisation du déploiement : VM + Docker Compose, piloté par GitHub Actions

**Statut :** Accepté — remplace [ADR-0005](0005-strategie-deploiement.md) pour la phase actuelle
**Date :** 08/12/2026

## Contexte

Les ADR-0003 à 0005 visent Azure Container Apps et un déploiement canary. Aujourd'hui, la solution comprend plus que l'API : MongoDB, un job d'entraînement, Airflow, Prometheus et Grafana. Tout cela est déjà décrit et testé avec Docker Compose (`docker-compose.prod.yml` + surcouches). Il faut une mise en production **automatique, reproductible et réversible**, sans réécrire l'infrastructure pour un service managé avant d'en avoir besoin.

Le pipeline doit couvrir trois points :

- **déclencheur** : la fusion d'une release validée sur `main` (GitFlow, [docs/ci-cd.md](../ci-cd.md)) ;
- **cible** : une machine qui exécute la même définition Compose que celle testée en CI ;
- **sécurité** : aucun secret dans le dépôt ni dans l'image, un accès au serveur restreint et un humain qui valide la mise en production.

## Options considérées

* **Option A. Déploiement manuel** (`ssh` + `docker compose pull/up` depuis un poste)
  * **Avantage :** rien à construire.
  * **Inconvénients :** non reproductible, dépend d'un poste, aucune trace et aucun retour arrière automatique. C'est contraire à ADR-0005 (« jamais depuis un poste local »).
* **Option B. VM + Docker Compose, déployée par GitHub Actions en SSH**
  * **Avantages :** même définition qu'en test, coût prévisible ([budget](../budget.md)) et toute la pile (Airflow, monitoring) sur une seule machine. Le retour arrière tient en un script.
  * **Inconvénients :** pas d'autoscaling, une seule machine (indisponibilité pendant une maintenance de la VM) et un OS à maintenir.
* **Option C. Azure Container Apps (cible de l'ADR-0005)**
  * **Avantages :** révisions, canary natif, autoscaling, pas d'OS à gérer.
  * **Inconvénients :** il faut reconstruire MongoDB (Cosmos DB), Airflow et le monitoring en services managés. Le coût mensuel est plus élevé ([budget](../budget.md)) et Azure doit être configuré (OIDC, Key Vault).

## Décision

**Option B** pour la phase actuelle. L'option C reste la cible quand la charge justifiera l'autoscaling.

Fonctionnement ([.github/workflows/deploy.yml](../../.github/workflows/deploy.yml), [scripts/deploy.sh](../../scripts/deploy.sh)) :

1. **Publication.** Sur `main`, les images `prod` (API) et `train` (job) sont construites. Le stage `test` du Dockerfile rejoue le lint, les tests et l'entraînement de fumée. Elles sont ensuite publiées sur ghcr.io avec les tags `X.Y.Z`, `sha-<commit>` et `latest`.
2. **Porte manuelle.** Le job `deploy` utilise l'environnement GitHub `production`, dont la règle de protection exige un relecteur. Il ne s'exécute que si la variable `DEPLOY_ENABLED` vaut `true`.
3. **Déploiement.** La CI copie en SSH la configuration d'exécution (fichiers Compose, configuration du monitoring et d'Airflow), jamais le code ni les secrets : le `.env.prod` est créé une fois sur le serveur. Le script tire l'image **immuable** `sha-<commit>` et redémarre l'API.
4. **Vérification et retour arrière.** Le script attend que le healthcheck `/health/ready` (modèle chargé) réponde « healthy ». Sinon, il relance la version précédente (`.deployed_tag`) et sort en erreur : le workflow passe au rouge.

Stratégie : **rolling update avec rollback automatique**, sur une seule instance.

## Conséquences

* **Interruption courte.** Pendant le redémarrage de l'API, il y a quelques secondes d'indisponibilité, acceptées à ce stade. Pour l'éviter, il faudra deux répliques derrière un reverse proxy, ou l'option C.
* **Secrets** dans l'environnement GitHub `production` : `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY` (clé dédiée, sans mot de passe, limitée à un utilisateur membre du groupe `docker`), `DEPLOY_KNOWN_HOSTS` (empreinte épinglée, pas de *trust on first use*) et `DEPLOY_PATH`. Le jeton de lecture du registre est le `GITHUB_TOKEN` éphémère du job.
* **Images et modèle découplés.** Le déploiement ne réentraîne pas : le modèle du volume `models` est conservé. Le réentraînement relève d'Airflow ([ADR-0015](0015-orchestration-batch-airflow.md)).
* **Promotion de modèle.** La porte qualité de l'ADR-0005 (métriques du nouveau modèle ≥ modèle en service) reste à brancher dans le DAG. En attendant, l'alerte `QualiteModeleInsuffisante` ([ADR-0008](0008-monitoring-metriques.md)) signale une régression.
* **Réversibilité.** La migration vers Container Apps ne touche ni le code ni les images : seul le job `deploy` change (déploiement de révision au lieu de SSH).
