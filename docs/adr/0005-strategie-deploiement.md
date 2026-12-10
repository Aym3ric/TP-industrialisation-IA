# ADR-0005 — Quelle stratégie de déploiement

**Statut :** Accepté comme cible (Container Apps) — phase actuelle sur une VM ([ADR-0012](0012-estimation-couts.md)) : rolling update + rollback automatique ([CI/CD](../ci-cd.md))
**Date :** 09/10/2026

## Contexte
Deux types de changements partent en production : des évolutions du **code** de l'API et de nouvelles **versions du modèle** (réentraînement). Une nouvelle version du modèle peut être techniquement correcte mais dégrader la qualité des décisions `express_eligible`, ce qui a un impact direct sur les promesses de livraison.
Nous voulons pouvoir déployer sans interruption de service, limiter l'exposition en cas de régression, et revenir en arrière rapidement.
Azure Container Apps (ADR-0004) gère nativement des **révisions** et la répartition du trafic entre elles.

## Options considérées

* **Option A. Recreate (arrêt puis redémarrage)**
  * **Avantage :** Le plus simple.
  * **Inconvénient :** Interruption de service, et 100 % des utilisateurs exposés immédiatement en cas de régression.
* **Option B. Rolling update**
  * **Avantage :** Pas d'interruption, comportement par défaut de la plupart des plateformes.
  * **Inconvénient :** Deux versions coexistent sans contrôle de la proportion de trafic, rollback lent.
* **Option C. Blue/Green**
  * **Avantage :** Bascule et rollback instantanés en changeant le trafic d'une révision à l'autre.
  * **Inconvénient :** Bascule « tout ou rien » : une régression du modèle touche tous les utilisateurs dès la bascule.
* **Option D. Canary (déploiement progressif)**
  * **Avantage :** Exposition progressive (ex : 10 % → 50 % → 100 %) avec comparaison des métriques entre ancienne et nouvelle version, rollback instantané.
  * **Inconvénient :** Nécessite des métriques et des seuils de validation définis à l'avance.
* **Option E. Shadow (miroir)**
  * **Avantage :** Le nouveau modèle reçoit le trafic réel sans que ses décisions soient utilisées : zéro risque métier.
  * **Inconvénient :** Double le coût d'inférence et demande une infrastructure de duplication des requêtes.

## Décision
**Option D (Canary)** via la répartition de trafic entre révisions d'Azure Container Apps, précédée d'une validation hors ligne du modèle.

*Justification :* Le canary limite l'impact d'une régression du modèle à une fraction des commandes, tout en offrant le rollback instantané du Blue/Green. Le shadow est pertinent mais surdimensionné à ce stade ; il pourra être envisagé pour des changements majeurs du modèle.

### Pipeline (GitHub Actions)
1. **CI :** tests unitaires + `run_prediction_tests` (`APP_ENV=test`), build de l'image taguée avec `model_version` et le SHA du commit, push vers Azure Container Registry.
2. **Porte qualité du modèle :** les métriques (`metrics.json` / MLflow) du nouveau modèle doivent être ≥ à celles du modèle en production, sinon le pipeline s'arrête.
3. **Déploiement en `test`**, puis validation manuelle pour la `prod`.
4. **Canary en `prod` :** nouvelle révision à 10 % du trafic → 50 % → 100 %, avec une période d'observation à chaque palier.
5. **Rollback automatique** (retour à 100 % sur l'ancienne révision) si le taux d'erreurs HTTP 5xx, la latence p95 ou la distribution des décisions `oui/non` dépassent les seuils définis.

## Conséquence
* La réponse de l'API contient déjà `model_version` ; cette valeur est stockée avec chaque prédiction (ADR-0001), ce qui permet de comparer les deux versions pendant le canary.
* Définir et documenter les seuils de rollback (erreurs, latence, dérive du taux de `oui`).
* Garder au moins la révision précédente active (à 0 % de trafic) pour permettre un rollback immédiat.
* Les déploiements en production ne se font jamais depuis un poste local, uniquement depuis le pipeline.
