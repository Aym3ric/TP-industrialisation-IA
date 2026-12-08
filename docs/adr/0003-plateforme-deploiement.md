# ADR-0003 — Quelle plateforme de déploiement pour l'API d'inférence

**Statut :** Accepté — conteneurs en place ; plateforme managée = cible, la phase actuelle tourne sous Docker Compose sur une VM ([ADR-0008](0008-automatisation-deploiement.md))
**Date :** 09/10/2026

## Contexte
L'API expose le modèle `express_eligible` (pipeline scikit-learn sérialisé en `joblib`) pour des prédictions unitaires en temps réel (`predict_single`) et en batch (`predict_batch`).
Le code est déjà découpé par environnement (`dev`, `test`, `prod`) via `APP_ENV`. Le modèle est léger (pas de GPU nécessaire) et la charge attendue est variable selon l'heure de la journée (pics de commandes en soirée).
Nous devons choisir sur quoi l'API s'exécute, de manière reproductible d'un environnement à l'autre.

## Options considérées

* **Option A. Machine virtuelle (VM) avec Python installé**
  * **Avantage :** Contrôle total, simple à comprendre.
  * **Inconvénient :** Configuration manuelle de l'OS et des dépendances, pas de reproductibilité entre environnements, scalabilité et mises à jour à gérer soi-même.
* **Option B. Conteneur Docker sur un service de conteneurs managé (serverless containers)**
  * **Avantage :** Image identique en dev/test/prod (seule `APP_ENV` change), autoscaling (y compris à zéro), pas de serveur à administrer, gestion native des révisions et du découpage de trafic.
  * **Inconvénient :** Moins de contrôle bas niveau, démarrage à froid si mise à l'échelle à zéro.
* **Option C. Orchestrateur Kubernetes (cluster managé)**
  * **Avantage :** Très flexible, standard de l'industrie, adapté à de nombreux services.
  * **Inconvénient :** Complexité opérationnelle et coût fixe du cluster disproportionnés pour une seule API.
* **Option D. Plateforme ML managée (endpoint d'inférence type Azure ML / SageMaker / Vertex AI)**
  * **Avantage :** Intégration native avec le registre de modèles et le monitoring ML.
  * **Inconvénient :** Coût plus élevé, verrouillage fournisseur fort, moins de contrôle sur l'API (contrat, validation, journalisation vers MongoDB).

## Décision
**Option B (Conteneur Docker sur un service de conteneurs managé)**

*Justification :* Le conteneur garantit la reproductibilité entre environnements, et un service managé évite d'administrer un cluster Kubernetes pour une seule API. L'autoscaling absorbe les pics de commandes sans surdimensionner.

## Conséquence
* Ajouter un `Dockerfile` (image Python slim, utilisateur non-root) et exposer le prédicteur via un serveur HTTP (ex : FastAPI + Uvicorn).
* Conformément à l'ADR-0002, les artéfacts (`.joblib`, `features.json`) sont embarqués dans l'image : **le tag de l'image correspond à la version du modèle** (`model_version`).
* Ajouter un endpoint de santé (`/health`) utilisé par la plateforme pour les sondes de disponibilité.
* Si le nombre de services augmente fortement, cette décision devra être réévaluée au profit de l'option C.
