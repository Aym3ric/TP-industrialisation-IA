# Estimation budgétaire

La décision qui en découle est consignée dans l'[ADR-0012](adr/0012-estimation-couts.md).

Coût mensuel de faire tourner Livraison Express Lite, pour la phase actuelle ([ADR-0014](adr/0014-automatisation-deploiement.md) : une VM + Docker Compose) et pour la cible managée ([ADR-0004](adr/0004-hebergement-cloud.md) : Azure Container Apps).

> **Tarifs indicatifs.** Il s'agit des prix publics Azure à l'usage, région *France Central* (données en UE, cf. [RGPD](rgpd.md)), hors taxes, arrondis à l'euro, sans remise négociée. À confirmer avec le [calculateur de prix Azure](https://azure.microsoft.com/pricing/calculator/) avant tout engagement : les prix changent et dépendent de la région.

## Hypothèses de charge

| Paramètre | Valeur retenue | Origine |
|---|---|---|
| Commandes évaluées | ~50 000 / jour, pics le soir à ~5 requêtes/s | ordre de grandeur d'un e-commerçant régional |
| Taille d'une commande | ~1 Ko dans MongoDB | 13 champs |
| Volume de la base analytique | ~20 Go à 3 ans (avec index) | 50 000 × 365 × 3 × ~1 Ko |
| Réentraînement | ~1 / jour, < 5 min | DAG Airflow, seuil de 500 nouvelles commandes |
| Logisticiens connectés au flux | < 50 | flux SSE |
| Pipelines CI/CD | ~60 / mois | ~3 PR par jour ouvré |

Une régression logistique répond en quelques millisecondes : la charge de l'API est faible. Ce sont **MongoDB et Airflow** qui dimensionnent la machine.

## Phase actuelle : une VM + Docker Compose

Empreinte mémoire mesurée sur les limites Compose : API 1 Go, `train` 1 Go (ponctuel), MongoDB 1 Go, Airflow (scheduler + webserver + PostgreSQL) ~4,5 Go, Prometheus + Grafana + exporter ~1 Go, soit **~8,5 Go**. On retient une VM de **4 vCPU / 16 Go** pour garder de la marge.

| Poste | Choix | €/mois |
|---|---|---:|
| Calcul | VM B4ms (4 vCPU, 16 Go), Linux, à l'usage | ~140 |
| Disque | SSD Premium P10, 128 Go (OS, volumes MongoDB, modèles, Prometheus) | ~20 |
| Sauvegarde | Azure Backup de la VM, rétention 30 jours | ~15 |
| Réseau | IP publique statique ; sortie < 100 Go (incluse) | ~4 |
| Registre d'images | ghcr.io : gratuit en public, ~1 € au-delà de 500 Mo en privé (rétention des 10 dernières versions, couches partagées) | ~1 |
| CI/CD | GitHub Actions : ~25 min-runner par PR, ~1 500 min/mois, dans le quota gratuit (2 000 min) | 0 |
| Monitoring | Prometheus + Grafana auto-hébergés sur la VM | 0 |
| TLS + domaine | Let's Encrypt (gratuit) + nom de domaine | ~1 |
| **Total infrastructure** | | **~180 €/mois** |
| Avec VM réservée 1 an (~-40 % sur le calcul) | | **~125 €/mois** |

Environnement de **test** : les environnements éphémères de la CI (MongoDB en mémoire, détruits après chaque run) ne coûtent rien de plus. Une VM de recette permanente (B2ms, 8 Go) ajouterait ~70 €/mois. Elle n'est pas prévue tant que la CI suffit.

## Cible : services managés Azure (ADR-0004)

| Poste | Choix | €/mois |
|---|---|---:|
| API | Container Apps, 0,5 vCPU / 1 Go, 2 répliques toujours actives (pas de démarrage à froid, haute disponibilité) | ~60 |
| Réentraînement | Container Apps Job déclenché par planification (remplace Airflow) | ~2 |
| Base analytique | Cosmos DB for MongoDB (vCore), tier M30 + 32 Go | ~200 |
| Registre | Azure Container Registry Basic | ~5 |
| Monitoring | Azure Monitor (collecte Prometheus managée) + Log Analytics ~5 Go/mois | ~20 |
| Secrets | Key Vault (quelques milliers d'opérations) | ~1 |
| Exposition | API Management, tier Consumption (authentification, quotas ; 1 M d'appels inclus) | ~5 |
| **Total infrastructure** | | **~290 €/mois** |

La cible coûte environ **+110 €/mois**. En échange : autoscaling, haute disponibilité, canary natif (ADR-0005), plus d'OS ni de base à maintenir. Le surcoût vient surtout de Cosmos DB, qui peut descendre en tier burstable (~60 €/mois) si les performances le permettent.

## Coût humain (le poste principal)

| Activité | Phase VM | Cible managée |
|---|---:|---:|
| Exploitation : mises à jour OS / Docker / MongoDB, sauvegardes, incidents | ~2 j/mois | ~0,5 j/mois |
| Suivi du modèle : alertes de dérive, revue des réentraînements | ~1 j/mois | ~1 j/mois |
| **Total, à 500 €/jour (TJM MLOps indicatif)** | **~1 500 €/mois** | **~750 €/mois** |

Le coût total de possession est donc proche entre les deux options : **~1 700 €/mois** sur VM contre **~1 050 €/mois** en managé. La différence d'infrastructure est compensée par le temps d'exploitation. La VM reste le bon choix **tant que l'équipe a déjà la compétence Docker et que la charge est stable**. La migration (ADR-0014, option C) se justifie dès que la disponibilité devient contractuelle ou que l'exploitation dépasse ~1 jour par mois.

## Leviers d'économie

- **Réservation** de la VM sur 1 ou 3 ans : de -40 % à -60 % sur le calcul.
- **Arrêt d'Airflow** au profit d'un cron ou d'un Container Apps Job si l'orchestration reste un DAG unique : -4,5 Go de RAM, soit une VM B2ms à ~70 €/mois.
- **Rétention** : 15 jours pour Prometheus (déjà configurée) et 10 dernières versions d'images sur ghcr.io. Pour MongoDB, l'agrégation au-delà de 3 ans est prévue au [RGPD](rgpd.md).
- **Image `prod` allégée** : sans MLflow, elle se télécharge plus vite et coûte moins en stockage et en transfert.
