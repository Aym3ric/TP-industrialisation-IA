# Architecture Decision Records

Chaque décision d'architecture est consignée dans un ADR : contexte, options considérées, décision, conséquences. Une décision n'est jamais réécrite : quand elle change, un nouvel ADR la remplace et le statut de l'ancien l'indique.

| N° | Décision | Statut |
|---|---|---|
| [0001](0001-stockage-commandes.md) | Stocker les commandes dans une base NoSQL orientée document | Accepté (précisé par 0006) |
| [0002](0002-stockage-artefacts-modele.md) | Artefacts du modèle sur fichier / volume, chargés au démarrage | Accepté, mis en œuvre |
| [0003](0003-plateforme-deploiement.md) | API conteneurisée sur un service managé | Accepté (cible ; phase actuelle : 0008) |
| [0004](0004-hebergement-cloud.md) | Hébergement Azure France Central et services associés | Accepté (cible) |
| [0005](0005-strategie-deploiement.md) | Déploiement canary sur Container Apps | Cible ; remplacé pour la phase actuelle par 0008 |
| [0006](0006-source-de-donnees-des-commandes.md) | Lire les commandes dans la base analytique MongoDB | Accepté, mis en œuvre |
| [0007](0007-securisation.md) | Sécurisation des entrées, sorties et accès aux données | Accepté, partiellement mis en œuvre |
| [0008](0008-automatisation-deploiement.md) | Déploiement automatisé : VM + Compose, GitHub Actions, rollback | Accepté, mis en œuvre |
| [0009](0009-orchestration-batch-airflow.md) | Réentraînement par lot orchestré par Airflow | Accepté, mis en œuvre |
| [0010](0010-monitoring.md) | Monitoring Prometheus + Grafana (service, modèle, données) | Accepté, mis en œuvre |
| [0011](0011-temps-reel-sse.md) | Notification temps réel des commandes express (SSE) | Accepté, mis en œuvre |

Modèle pour un nouvel ADR : `NNNN-titre-court.md` avec les sections **Statut / Date**, **Contexte**, **Options considérées**, **Décision**, **Conséquences**.
