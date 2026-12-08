# ADR-0011 — Solution de monitoring (performance du machine learning)

**Statut :** Accepté — niveaux 1 et 2 mis en œuvre ; dérive des entrées et performance réelle planifiées
**Date :** 08/12/2026

Série observabilité : [métriques](0008-monitoring-metriques.md), [traces](0009-monitoring-traces.md), [logs](0010-monitoring-logs.md), **performance du modèle** (cet ADR).

## Contexte

Un modèle peut se dégrader **sans aucune erreur technique** : l'API répond en 20 ms avec un code 200, mais ses décisions `express_eligible` sont fausses parce que les commandes ont changé (nouvelle zone, hiver, hausse des poids) ou parce qu'un réentraînement a produit un moins bon modèle. Les promesses de livraison express en dépendent directement.

Trois questions, de la plus simple à la plus coûteuse :

1. **Le modèle était-il bon à l'entraînement ?** Métriques sur le jeu de test (accuracy, precision, recall, F1, ROC AUC), calculées par [ml_trainer.py](../../src/livraison_express_lite/core/learning/ml_trainer.py).
2. **Le modèle se comporte-t-il comme d'habitude ?** Sans étiquettes : distribution des décisions et des probabilités, distribution des variables d'entrée.
3. **Le modèle a-t-il raison ?** Il faut la vérité terrain : la livraison express a-t-elle été tenue ? Elle arrive **après** la prédiction, et l'ERP ne la fournit pas encore : les étiquettes sont aujourd'hui **simulées** par une règle métier ([labeling.py](../../src/livraison_express_lite/domain/labeling.py), ADR-0006).

## Options considérées

* **Option A. Évaluation hors ligne seulement** (métriques de validation dans MLflow)
  * **Avantage :** déjà en place.
  * **Inconvénients :** rien ne se voit entre deux entraînements ; personne ne regarde MLflow en exploitation.
* **Option B. Indicateurs du modèle dans Prometheus / Grafana** (pile de l'[ADR-0008](0008-monitoring-metriques.md))
  * **Avantages :** mêmes outils, mêmes alertes et même tableau de bord que le reste du système ; temps réel ; aucune donnée personnelle (compteurs et histogrammes).
  * **Inconvénients :** PromQL convient pour les sorties du modèle, mal pour des tests statistiques de dérive des entrées (PSI, Kolmogorov-Smirnov).
* **Option C. Outil dédié au monitoring ML** (Evidently, NannyML, WhyLabs, Azure ML model monitoring)
  * **Avantages :** tests de dérive par variable, rapports prêts à l'emploi, estimation de performance sans étiquettes (NannyML).
  * **Inconvénients :** une brique de plus ; les offres SaaS envoient les données de production à un tiers ; Azure ML n'existe pas en phase VM.
* **Option D. Rapprochement avec la vérité terrain** (jointure prédiction ↔ résultat de livraison)
  * **Avantages :** seule mesure de la **vraie** performance (précision et rappel en production).
  * **Inconvénients :** demande d'historiser chaque prédiction et de recevoir le résultat de livraison de l'ERP ; délai de plusieurs heures à plusieurs jours.

## Décision

Une surveillance **en trois niveaux**, chacun ajouté quand ses données existent :

**Niveau 1 — Qualité à l'entraînement (en place).** Chaque entraînement trace ses métriques dans MLflow et les écrit dans `model_card.json`. L'API les expose (`GET /model`, `model_validation_metric{metric}`) ; le tableau de bord les affiche.

**Niveau 2 — Comportement en production, sans étiquettes (option B, en place).**

| Indicateur | Métrique | Alerte |
|---|---|---|
| Qualité du modèle servi | `model_validation_metric{metric="roc_auc"}` | `QualiteModeleInsuffisante` : ROC AUC < 0,75 (0,81 aujourd'hui) |
| Fraîcheur | `model_trained_timestamp_seconds` | `ModeleTropAncien` : plus de 7 jours (le DAG Airflow ne tourne plus) |
| Dérive des décisions | `predictions_total{decision}` | `DeriveDecisionsExpress` : la part d'express sur 1 h s'écarte de plus de 15 points de celle sur 24 h (au moins 50 prédictions, pendant 30 min) |
| Confiance du modèle | `prediction_probability` (histogramme) | tableau de bord : un glissement des probabilités vers 0,5 signale un modèle moins sûr |
| Version | `model_info{version}` | tableau de bord : relier une rupture de courbe à un changement de modèle |

**Niveau 3a — Dérive des entrées (option C, planifiée), en batch.** Le DAG [retrain_express_model](../../airflow/dags/retrain_express_model.py) calcule, avec **Evidently** (bibliothèque open source, exécutée sur la VM), la dérive de chaque variable (distance, poids, zone, météo, heure…) entre les données d'entraînement du modèle en service et les nouvelles commandes. Le rapport HTML est archivé dans MLflow et la part de variables en dérive est écrite dans la model card, donc exposée à Prometheus. Une dérive forte déclenche le réentraînement même sous le seuil de `MIN_NEW_ORDERS`.

**Niveau 3b — Porte qualité avant promotion (planifiée).** Le DAG ne remplace le modèle en service que si le nouveau fait au moins aussi bien sur un même jeu de test (ROC AUC ≥ celui du modèle en service − 0,01) ; sinon il garde l'ancien et échoue, ce qui est visible dans Airflow.

**Niveau 4 — Performance réelle (option D, quand les étiquettes existeront).** Historiser chaque prédiction (`order_id`, version du modèle, probabilité, décision) dans une collection `predictions` soumise au même TTL RGPD que `orders`, puis la joindre au résultat de livraison de l'ERP pour calculer précision et rappel par semaine et par zone.

Le seuil de décision (`MODEL_THRESHOLD`, 0,5 par défaut) et les seuils d'alerte sont des **choix métier** à revoir avec la logistique : un faux « oui » (promesse express non tenue) coûte plus cher qu'un faux « non ».

## Conséquences

* **Alerte précoce, pas preuve.** Une dérive des décisions peut venir d'un vrai changement de clientèle (soldes, météo) et non d'un modèle défaillant : l'alerte demande une analyse, pas un rollback automatique.
* **Limite assumée des étiquettes simulées.** Tant que les étiquettes sont simulées, une bonne ROC AUC prouve que le modèle apprend la règle, pas qu'il prédit la réalité : le niveau 4 est le seul qui réponde à la question métier.
* **Pas de données personnelles dans la supervision.** Les niveaux 1 et 2 ne manipulent que des agrégats. Le niveau 3a lit les commandes dans le DAG, sur la VM, comme l'entraînement. Le niveau 4 crée une nouvelle donnée à inscrire au registre des traitements ([rgpd.md](../rgpd.md)).
* **Coût.** Niveaux 1 et 2 : nul (pile existante). Niveau 3 : une dépendance Python dans l'image `train` uniquement, pas dans l'API.
