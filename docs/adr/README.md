# Architecture Decision Records

Chaque décision d'architecture est consignée dans un ADR : contexte, options considérées, décision, conséquences. Une décision n'est jamais réécrite : quand elle change, un nouvel ADR la remplace et le statut de l'ancien l'indique.

## Décisions du cours

| N° | Question | Décision | Statut |
|---|---|---|---|
| [0001](0001-stockage-commandes.md) | Stockage des commandes | Base NoSQL orientée document | Accepté (précisé par 0006) |
| [0002](0002-stockage-artefacts-modele.md) | Stockage des artefacts de modèle | Fichier / volume Docker, chargé au démarrage, avec model card | Accepté, mis en œuvre |
| [0003](0003-plateforme-deploiement.md) | Quelle plateforme de déploiement ? | API conteneurisée sur un service managé | Accepté (cible ; phase actuelle : 0014) |
| [0004](0004-hebergement-cloud.md) | Cloud, on-premise ou local ? | Cloud Azure, France Central | Accepté (cible ; phase actuelle sur une VM Azure) |
| [0005](0005-strategie-deploiement.md) | Quelle stratégie de déploiement ? | Canary sur Container Apps | Cible ; remplacé pour la phase actuelle par 0014 |
| [0006](0006-source-de-donnees-des-commandes.md) | PostgreSQL, MongoDB, autre ? | MongoDB, la base analytique alimentée par l'ETL | Accepté, mis en œuvre |
| [0007](0007-securisation.md) | Comment sécuriser les entrées, sorties et accès à la donnée ? | Validation stricte, secrets hors dépôt, conteneurs durcis, moindre privilège | Accepté, partiellement mis en œuvre |
| [0008](0008-monitoring-metriques.md) | Solution de monitoring (métriques) | Prometheus + Grafana | Accepté, mis en œuvre |
| [0009](0009-monitoring-traces.md) | Solution de monitoring (traces) | OpenTelemetry + Grafana Tempo | Accepté, mise en œuvre planifiée |
| [0010](0010-monitoring-logs.md) | Solution de monitoring (logs) | Sortie standard, JSON structuré, Grafana Loki + Alloy | Accepté, partiellement mis en œuvre |
| [0011](0011-monitoring-performance-ml.md) | Solution de monitoring (performance du ML) | Surveillance en niveaux : validation, dérive des décisions, dérive des entrées, vérité terrain | Accepté, niveaux 1-2 mis en œuvre |
| [0012](0012-estimation-couts.md) | Estimation des coûts | VM + Compose (~180 €/mois, ~125 € réservée) ; managé (~290 €/mois) quand l'exploitation le justifie | Accepté |
| [0013](0013-donnees-personnelles.md) | Identification des données personnelles + prise en compte dans l'architecture | Données pseudonymisées, minimisées par composant, TTL de 3 ans, hébergement UE | Accepté, mis en œuvre (sauf authentification) |

## Décisions complémentaires

| N° | Question | Décision | Statut |
|---|---|---|---|
| [0014](0014-automatisation-deploiement.md) | Comment automatiser la mise en production ? | VM + Compose, GitHub Actions, rollback automatique | Accepté, mis en œuvre |
| [0015](0015-orchestration-batch-airflow.md) | Qui déclenche le réentraînement ? | Airflow, selon le volume de nouvelles commandes | Accepté, mis en œuvre |
| [0016](0016-temps-reel-sse.md) | Comment prévenir le logisticien en temps réel ? | Lecture incrémentale de MongoDB + Server-Sent Events | Accepté, mis en œuvre |

Modèle pour un nouvel ADR : `NNNN-titre-court.md` avec les sections **Statut / Date**, **Contexte**, **Options considérées**, **Décision**, **Conséquences**.
