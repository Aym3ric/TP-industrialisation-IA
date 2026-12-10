# ADR-0012 — Estimation des coûts : une VM + Docker Compose aujourd'hui, services managés quand l'exploitation le justifie

**Statut :** Accepté — chiffrage détaillé dans [docs/budget.md](../budget.md) ; tarifs indicatifs à confirmer avec le calculateur Azure
**Date :** 10/12/2026

## Contexte

Les ADR-0003 à 0005 visent une cible managée (Azure Container Apps, Cosmos DB). La solution actuelle compte pourtant plus que l'API : MongoDB, le job d'entraînement, Airflow, Prometheus et Grafana. Il faut savoir **combien coûte chaque option par mois**, infrastructure **et** temps humain, pour choisir où tourner aujourd'hui et savoir quand changer.

Hypothèses de charge retenues ([budget.md](../budget.md#hypothèses-de-charge)) :

| Paramètre | Valeur |
|---|---|
| Commandes évaluées | ~50 000 par jour, pics à ~5 requêtes/s |
| Base analytique | ~1 Ko par commande, ~20 Go à 3 ans (durée de conservation, [ADR-0013](0013-donnees-personnelles.md)) |
| Réentraînement | ~1 par jour, moins de 5 min |
| CI/CD | ~60 pipelines par mois |

Une régression logistique répond en quelques millisecondes : ce sont **MongoDB et Airflow** qui dimensionnent la machine (~8,5 Go de RAM au total d'après les limites Compose), pas l'API.

Prix publics Azure à l'usage, région France Central (données en UE), hors taxes, sans remise.

## Options considérées

* **Option A. Local / poste du développeur**
  * **Coût :** 0 €.
  * **Inconvénients :** ni disponibilité, ni sauvegarde, ni accès pour les systèmes de commande. Réservé au dev.
* **Option B. Une VM Azure + Docker Compose** (B4ms : 4 vCPU, 16 Go)
  * **Coût infrastructure :** **~180 €/mois** à l'usage (VM ~140, disque ~20, sauvegarde ~15, IP ~4, registre et domaine ~2), **~125 €/mois** avec une réservation d'un an. CI/CD (GitHub Actions, quota gratuit) et monitoring (auto-hébergé) : 0 €.
  * **Coût humain :** ~3 j/mois (exploitation de l'OS, de Docker et de MongoDB, suivi du modèle), soit ~1 500 €/mois à 500 €/j.
  * **Inconvénients :** un seul serveur (pas de haute disponibilité), mises à jour et sauvegardes à la charge de l'équipe.
* **Option C. Services managés Azure** (Container Apps ×2 répliques, Container Apps Job, Cosmos DB for MongoDB vCore M30, ACR, Azure Monitor, Key Vault, API Management Consumption)
  * **Coût infrastructure :** **~290 €/mois**, dont ~200 € pour Cosmos DB (~60 € en tier burstable si les performances suffisent).
  * **Coût humain :** ~1,5 j/mois, soit ~750 €/mois.
  * **Inconvénients :** adaptation de l'infrastructure (Bicep/Terraform), dépendance au fournisseur, coût de la base élevé pour le volume en jeu.
* **Option D. Kubernetes managé (AKS)**
  * **Coût infrastructure :** ≥ 3 nœuds pour la haute disponibilité, soit plus de 300 €/mois avant la base de données.
  * **Inconvénients :** compétence Kubernetes requise, surdimensionné pour une API et un job.

| | Infrastructure | Humain | **Total** |
|---|---:|---:|---:|
| B. VM + Compose | ~180 € (~125 € réservée) | ~1 500 € | **~1 700 €/mois** |
| C. Managé | ~290 € | ~750 € | **~1 050 €/mois** |

## Décision

**Option B pour la phase actuelle**, en visant la réservation d'un an une fois la charge confirmée (~125 €/mois). Elle exécute la même définition Compose que celle testée en CI ([ADR-0014](0014-automatisation-deploiement.md)) et ne demande aucune réécriture de l'infrastructure.

**Option C comme cible**, déclenchée par l'un de ces signaux :

- la disponibilité devient contractuelle (engagement de service vers la logistique) ;
- l'exploitation de la VM dépasse ~1 jour par mois de façon durable (le surcoût d'infrastructure de C est alors remboursé) ;
- la charge impose plusieurs répliques de l'API.

Le budget est suivi chaque mois (Azure Cost Management, budget à 200 € avec alerte à 80 %) et réévalué à chaque changement d'architecture.

## Conséquences

* **Le coût dominant est humain.** L'écart d'infrastructure (~110 €/mois) pèse peu face au temps d'exploitation : le choix se fait sur la compétence de l'équipe et la disponibilité attendue, pas sur la facture Azure.
* **Leviers d'économie identifiés** : réservation de la VM (-40 à -60 % sur le calcul) ; remplacement d'Airflow par un cron ou un Container Apps Job s'il reste un seul DAG (-4,5 Go de RAM, VM B2ms à ~70 €/mois) ; rétentions bornées (Prometheus 15 jours, 10 versions d'images, TTL MongoDB) ; image `prod` sans MLflow (388 Mo).
* **Pas de recette permanente.** Les environnements de test sont éphémères en CI (0 €) ; une VM de recette ajouterait ~70 €/mois.
* **Chiffres à confirmer.** Les tarifs changent : ils sont à revalider avec le calculateur Azure avant tout engagement, et la réservation ne se prend qu'après un mois de mesure réelle.
