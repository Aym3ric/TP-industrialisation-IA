# Pipeline CI/CD : du poste du développeur à la production

Ce document décrit le chemin d'une modification, du commit local jusqu'à la production, et ce qui est vérifié à chaque étape. Les décisions correspondantes sont dans les ADR [0005](adr/0005-strategie-deploiement.md) (stratégie cible) et [0014](adr/0014-automatisation-deploiement.md) (automatisation actuelle).

## Vue d'ensemble

```mermaid
flowchart LR
    dev["Poste du développeur<br/>ruff · pytest<br/>docker compose test"] -->|push feature/*| ci1

    subgraph GH["GitHub Actions"]
        ci1["CI · ci.yml<br/>1 lint + tests unitaires<br/>2 contrôle ETL + smoke test<br/>3 hadolint + Trivy"]
        rel["Release · release.yml<br/>CI complète puis<br/>build prod + train<br/>tags X.Y.Z-rc.N"]
        dep["Deploy · deploy.yml<br/>build prod + train<br/>tags X.Y.Z, sha, latest"]
        gate{{"Approbation<br/>environnement production"}}
    end

    ci1 -->|PR verte, revue| develop[(develop)]
    develop -->|merge dans release| rel
    rel -->|images rc| ghcr[(ghcr.io)]
    rel -->|PR release → main| main[(main)]
    main --> dep --> ghcr
    dep --> gate -->|SSH| prod["Serveur de production<br/>scripts/deploy.sh<br/>pull → restart API → healthcheck<br/>rollback auto si KO"]
    ghcr -. pull sha-commit .-> prod

    airflow["Airflow (en production)<br/>réentraînement par lot"] -. hors CI/CD .-> prod
```

> **Entraîner n'est pas déployer.** La CI/CD produit du code et des images, jamais un modèle de production. Le modèle est réentraîné sur les données de production par Airflow, quand assez de nouvelles commandes sont arrivées ([ADR-0015](adr/0015-orchestration-batch-airflow.md)).

## Branches (GitFlow)

| Branche | Rôle | Créée depuis | Fusionnée dans | Workflow déclenché |
|---|---|---|---|---|
| `feature/*` | une fonctionnalité | `develop` | `develop` (PR) | `ci.yml` |
| `develop` | intégration continue des fonctionnalités | — | `release/*` | `ci.yml` |
| `release` | stabilisation d'une version (celle de `pyproject.toml`), images candidates | `develop` | `main` (puis `main` → `develop`) | `release.yml` |
| `main` | ce qui est en production | — | — | `deploy.yml` |
| `hotfix/*` | correctif urgent de production | `main` | `main` + `develop` | `ci.yml` |

Les fusions se font par pull request, avec un commit de merge (`--no-ff`) qui garde la trace de chaque branche. Le modèle de PR ([.github/pull_request_template.md](../.github/pull_request_template.md)) rappelle les vérifications attendues.

## Étapes et contrôles

### 0. En local

```bash
ruff check . && pytest                                    # quelques secondes
docker compose -f docker-compose.test.yml build
docker compose -f docker-compose.test.yml run --rm smoke-test   # chaîne complète
docker compose -f docker-compose.test.yml down -v
```

### 1. Intégration continue : [ci.yml](../.github/workflows/ci.yml)

Déclenchée sur chaque PR vers `develop`, `main` ou `release/*`, et sur chaque push de `develop`, `feature/*` et `hotfix/*`. Un nouveau push annule l'exécution précédente de la même branche.

| Job | Contenu | Bloquant |
|---|---|---|
| `quality` | `ruff check .`, `pytest -v` (API, modèle, dépôts, flux temps réel, monitoring), rapport `pylint` | ruff, pytest : oui ; pylint : non (rapport) |
| `etl-smoke` | Environnement [docker-compose.test.yml](../docker-compose.test.yml) : MongoDB éphémère, jeu ERP figé (`seed`, 1 000 commandes), **`etl-check`** (chaque document chargé passe la validation du contrat de données, étiquettes binaires, deux classes présentes), entraînement, API saine, **smoke test** (commande facile = oui, difficile = non, commande express reçue sur le flux SSE, métriques présentes) | oui |
| `image-scan` | `hadolint` sur le Dockerfile, build de l'image `prod`, affichage de sa taille, **Trivy** (rapport CRITICAL/HIGH ; échec sur CRITICAL corrigeable) | oui |

`etl-smoke` et `image-scan` tournent en parallèle après `quality`. Le Dockerfile lui-même rejoue `ruff`, `pytest` et un entraînement de fumée dans son stage `test` : **aucune image ne peut être construite à partir d'un code qui échoue à ses tests**.

### 2. Release candidate : [release.yml](../.github/workflows/release.yml)

Déclenchée par un push sur `release` (ou une branche `release/*` si l'on renomme un jour la branche longue durée : Git n'accepte pas les deux à la fois). Elle rejoue **toute** la CI (`workflow_call` de `ci.yml`). Si tout passe, elle construit les images `prod` (API, sans MLflow) et `train` (job d'entraînement), puis les publie sur `ghcr.io/<owner>/<repo>[-train]` :

- `X.Y.Z-rc.N` : X.Y.Z lu dans `pyproject.toml`, N = numéro d'exécution ;
- `release` : la dernière candidate.

L'authentification au registre utilise le `GITHUB_TOKEN` éphémère du job (permission `packages: write`) : aucun jeton personnel n'est stocké.

### 3. Mise en production : [deploy.yml](../.github/workflows/deploy.yml)

Déclenchée par la fusion de la release dans `main`.

1. **publish** : images finales `X.Y.Z`, `sha-<commit>` (immuable) et `latest`.
2. **deploy** (actif si la variable de dépôt `DEPLOY_ENABLED` vaut `true`) :
   - **porte manuelle** : l'environnement GitHub `production` exige l'approbation d'un relecteur ;
   - copie en SSH de la configuration d'exécution seulement (Compose, Prometheus, Grafana, Airflow) ; le `.env.prod` existe déjà sur le serveur ;
   - [scripts/deploy.sh](../scripts/deploy.sh) : pull de `sha-<commit>`, redémarrage de l'API, attente du healthcheck `/health/ready` (≤ 150 s) ;
   - **rollback automatique** sur la version précédente (`.deployed_tag`) si l'API n'est pas saine ; le workflow passe alors au rouge.

### 4. Après la mise en production

- **Monitoring** ([ADR-0008](adr/0008-monitoring-metriques.md) à [0011](adr/0011-monitoring-performance-ml.md)) : le tableau de bord Grafana et les alertes Prometheus couvrent la disponibilité, la latence, les erreurs, l'âge et la qualité du modèle, ainsi que la dérive des décisions.
- **Réentraînement** ([ADR-0015](adr/0015-orchestration-batch-airflow.md)) : le DAG Airflow relance le job `train` puis recharge l'API.
- **Dépendances** : [Dependabot](../.github/dependabot.yml) ouvre chaque semaine des PR de mise à jour (pip, images Docker, actions) vers `develop`. Elles passent la même CI.

## Secrets et variables

| Nom | Où | Usage |
|---|---|---|
| `GITHUB_TOKEN` | automatique, éphémère | push (release, deploy) et pull (serveur) sur ghcr.io |
| `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_PATH` | secrets de l'environnement `production` | cible SSH |
| `DEPLOY_SSH_KEY` | secret de l'environnement `production` | clé privée dédiée au déploiement |
| `DEPLOY_KNOWN_HOSTS` | secret de l'environnement `production` | empreinte du serveur (pas de *trust on first use*) |
| `DEPLOY_ENABLED`, `PRODUCTION_URL` | variables du dépôt | activer le job, lien affiché dans GitHub |
| `.env.prod` | **sur le serveur uniquement** | mots de passe MongoDB, Airflow, Grafana |

Les permissions des workflows sont minimales par défaut (`contents: read`) et élargies job par job (`packages: write` pour publier, `packages: read` pour déployer).

## Mise en place (une fois)

1. Settings → Environments → `production` : ajouter un *required reviewer* et les secrets `DEPLOY_*`.
2. Settings → Variables : `DEPLOY_ENABLED=true`, `PRODUCTION_URL=https://…`.
3. Sur le serveur : Docker + Compose, un utilisateur `deploy` membre du groupe `docker`, sa clé publique dans `authorized_keys`, puis `DEPLOY_PATH/.env.prod` (copie de [.env.prod.example](../.env.prod.example)).
4. Settings → Branches : protéger `main` et `develop` (PR obligatoire, CI verte requise).
