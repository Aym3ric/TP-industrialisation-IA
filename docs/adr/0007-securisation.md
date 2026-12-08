# ADR-0007 — Comment sécuriser les entrées, les sorties et l'accès à la donnée

**Statut :** Accepté — partiellement mis en œuvre (validation des entrées, secrets, conteneurs durcis) ; authentification de l'API encore à faire (README, Limites connues)
**Date :** 09/10/2026

## Contexte
L'API reçoit des commandes depuis des systèmes externes, renvoie une décision d'éligibilité et enregistre chaque commande et sa prédiction dans Cosmos DB for MongoDB (ADR-0001, ADR-0004). Les données comportent des informations commerciales (`order_value_eur`, `customer_type`, `delivery_zone`) qui doivent être protégées (RGPD, secret commercial).
Aujourd'hui, `predict_single` ne vérifie que la **présence** des variables : ni les types, ni les bornes, ni les valeurs catégorielles ne sont contrôlés, et l'API n'a aucune authentification.
Trois surfaces sont à sécuriser : **les entrées**, **les sorties** et **l'accès à la donnée**.

## Options considérées

### 1. Authentification des appelants
* **Option A. Aucune (réseau interne uniquement)**
  * **Avantage :** Rien à mettre en place.
  * **Inconvénient :** Tout ce qui atteint le réseau peut appeler l'API, aucune traçabilité.
* **Option B. Clé d'API par client, gérée par Azure API Management**
  * **Avantage :** Simple à intégrer pour les systèmes consommateurs, révocable par client, quotas par clé.
  * **Inconvénient :** Secret partagé longue durée, à faire tourner régulièrement.
* **Option C. OAuth2 / Microsoft Entra ID (jetons JWT)**
  * **Avantage :** Jetons de courte durée, identité forte, gestion des rôles.
  * **Inconvénient :** Plus complexe à intégrer pour les appelants.

### 2. Accès de l'API aux données et secrets
* **Option A. Chaîne de connexion dans le code ou une variable d'environnement en clair**
  * **Inconvénient :** Fuite possible via Git, les logs ou l'image Docker.
* **Option B. Secrets dans Azure Key Vault + Managed Identity**
  * **Avantage :** Aucun secret dans le code ni dans l'image, accès révocable et audité.
  * **Inconvénient :** Configuration RBAC supplémentaire.

## Décision
* **Authentification :** **Option C (OAuth2 / Entra ID)** pour les applications internes, **Option B (clé d'API via API Management)** toléré pour les partenaires externes ne supportant pas OAuth2.
* **Secrets et accès aux données :** **Option B (Key Vault + Managed Identity)**.
* Mesures complémentaires détaillées ci-dessous.

### Entrées
* **Validation stricte du schéma** avec Pydantic avant tout appel au modèle :
  * types imposés et bornes reprises de `OrderDataValidator` (`hour` ∈ [0, 23], `distance_km` ≥ 0, `weight_kg` ≥ 0, `carrier_capacity` ∈ [0, 1], `stock_available` ∈ {0, 1}…) ;
  * listes fermées pour les catégories (`weather`, `delivery_zone`, `customer_type`) ;
  * **rejet des champs inconnus** (`extra = "forbid"`) et taille de requête limitée ;
  * taille maximale des lots pour `predict_batch`.
* **HTTPS obligatoire** (TLS 1.2 minimum), terminé par API Management.
* **Limitation de débit et quotas** par client dans API Management (protection contre les abus et l'extraction du modèle par requêtes massives).
* Le seuil de décision (`threshold`) n'est **pas** modifiable par l'appelant : il est fixé côté serveur par configuration.

### Sorties
* La réponse ne contient que le contrat prévu : `express_eligible`, `decision`, `probability`, `model_version`, `prediction_timestamp`.
* **Aucune trace d'exception** ni détail interne renvoyé : erreurs normalisées (`400` validation, `401/403` accès, `429` quota, `500` générique) avec un identifiant de corrélation.
* Envisager d'arrondir ou de masquer `probability` pour les partenaires externes afin de limiter la rétro-ingénierie du modèle.
* **Logs applicatifs sans données sensibles** : pas de `order_value_eur` ni d'identifiant client dans Application Insights ; seules les métadonnées techniques (latence, version, code retour) y sont tracées.

### Accès à la donnée
* L'API accède à Cosmos DB et à Blob Storage via sa **Managed Identity**, avec des rôles au **moindre privilège** : l'API peut seulement **écrire** dans la collection de l'historique ; le pipeline de réentraînement a un accès **lecture seule**.
* Cosmos DB, Blob Storage et Key Vault ne sont accessibles que par **Private Endpoint** (accès public désactivé) ; Container Apps est intégré au même réseau virtuel.
* **Chiffrement** au repos (natif Azure) et en transit (TLS).
* **Séparation des environnements** : une base et un Key Vault par environnement ; aucune donnée de production copiée en `dev` / `test` (les données synthétiques de `OrderDataProvider` suffisent).
* **Rétention** : durée de conservation définie pour l'historique (TTL sur la collection), conformément au RGPD.
* **Accès humain** à la production via des groupes Entra ID, journalisés, sans compte partagé.

## Conséquence
* Ajouter un modèle Pydantic `OrderRequest` reprenant les règles de `OrderDataValidator` (une seule source de vérité pour les bornes).
* Déployer API Management devant Container Apps et n'autoriser l'ingress de Container Apps que depuis API Management.
* Supprimer toute chaîne de connexion des fichiers de configuration ; les lire depuis Key Vault au démarrage.
* Ajouter au pipeline CI une analyse des dépendances et de l'image (ex : `pip-audit`, Trivy) et une détection de secrets.
* Le coût d'API Management et des Private Endpoints est à surveiller ; en `dev`, une version simplifiée (clé d'API, accès public restreint par IP) est acceptable.
