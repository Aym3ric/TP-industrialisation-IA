# ADR-0004 — Cloud, on-premise ou local ? Et quels services cloud

**Statut :** Accepté comme cible — phase actuelle sur une VM Azure France Central ([ADR-0008](0008-automatisation-deploiement.md), [budget](../budget.md))
**Date :** 09/10/2026

## Contexte
L'ADR-0003 retient un déploiement conteneurisé sur un service managé, et l'ADR-0001 une base NoSQL orientée document pour l'historique des commandes.
Il faut décider où héberger l'ensemble (API, base de données, suivi MLflow, secrets) en tenant compte du coût, de la disponibilité, de l'effort d'exploitation et de la localisation des données (clients européens, RGPD).

## Options considérées

* **Option A. Local (poste du développeur)**
  * **Avantage :** Gratuit, immédiat, déjà en place (`mlflow.db`, dossier `artifacts/`).
  * **Inconvénient :** Aucune disponibilité ni sécurité réseau, non accessible par les systèmes de commande. Acceptable uniquement pour l'environnement `dev`.
* **Option B. On-premise (serveurs de l'entreprise)**
  * **Avantage :** Maîtrise totale des données et du matériel.
  * **Inconvénient :** Investissement matériel, équipe d'exploitation nécessaire, scalabilité limitée par le matériel acheté, délais de mise à disposition.
* **Option C. Cloud public**
  * **Avantage :** Services managés (pas de serveur à maintenir), paiement à l'usage, scalabilité, hébergement possible en région UE.
  * **Inconvénient :** Dépendance au fournisseur, coûts à surveiller, compétences cloud nécessaires.

## Décision
**Option C (Cloud public — Microsoft Azure, région France Central)**, l'option A restant utilisée pour le développement local.

*Justification :* Les services managés correspondent directement aux décisions précédentes (conteneurs serverless, base document), la région France Central garde les données en UE, et les crédits étudiants Azure couvrent le coût du projet.

### Services retenus

| Besoin | Service Azure | Lien ADR |
|---|---|---|
| Exécution de l'API | **Azure Container Apps** | ADR-0003 |
| Stockage des images Docker | **Azure Container Registry** | ADR-0003 |
| Historique des commandes / prédictions | **Azure Cosmos DB for MongoDB** (compatible API MongoDB) | ADR-0001 |
| Suivi des expériences / futur Model Registry | **MLflow** sur Container Apps avec stockage **Azure Blob Storage** | ADR-0002 |
| Secrets (chaînes de connexion, clés API) | **Azure Key Vault** | ADR-0007 |
| Exposition et protection de l'API | **Azure API Management** | ADR-0007 |
| Logs et métriques | **Azure Monitor / Application Insights** | ADR-0005 |
| CI/CD | **GitHub Actions** (authentification OIDC vers Azure) | ADR-0005 |

## Conséquence
* Chaque environnement (`dev`, `test`, `prod`) dispose de son propre groupe de ressources ; `dev` peut rester en local.
* L'infrastructure doit être décrite en code (Bicep ou Terraform) pour être reproductible.
* Les configurations `src/infrastructure/*/config.py` devront lire les paramètres (URI MongoDB, URI MLflow) depuis des variables d'environnement plutôt que des chemins codés en dur.
* Utiliser l'API MongoDB de Cosmos DB limite le verrouillage : une migration vers MongoDB Atlas ou un autre cloud reste possible sans changer le code applicatif.
* Mettre en place des alertes budgétaires sur l'abonnement.
