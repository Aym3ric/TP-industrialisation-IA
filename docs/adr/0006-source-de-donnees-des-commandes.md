# ADR-0006 — PostgreSQL, MongoDB ou autre ? Source de données des commandes : MongoDB (base analytique)

- **Statut** : Accepté — mis en œuvre (`MongoOrderRepository`, `MongoOrderFeed`) ; l'orchestration du réentraînement a été décidée dans l'[ADR-0013](0013-orchestration-batch-airflow.md)
- **Date** : 2026-10-29
- **Décideur** : Aymeric Thevenet
- **Périmètre** : `OrderRepository` (`src/livraison_express_lite/infrastructure/order_repository.py`)

## Contexte

Jusqu'ici, l'application lit des commandes générées en mémoire (`InMemoryOrderRepository`). Pour entraîner le modèle sur des données réelles, puis prédire et exposer l'API à partir de ces données, il faut brancher une vraie implémentation d'`OrderRepository`. Le contrat comprend `save`, `get`, `get_all` et `count`. Les erreurs doivent être celles du domaine, pas celles du pilote de base de données.

L'entreprise dispose de deux bases qui contiennent les commandes :

```
ERP Pro 2015  <── temps réel, bilatéral ──>  PostgreSQL  ── temps réel, unilatéral (ETL) ──>  MongoDB
                                             (production)                                      (analytique)
```

| | PostgreSQL | MongoDB |
|---|---|---|
| Rôle | Base de production, synchronisée avec l'ERP | Base analytique, montée pour les Data Analysts |
| Ancienneté | Depuis 2015 | Depuis 2023 |
| Schéma | Modifié en 2017 puis en 2023 | Alimenté par l'ETL depuis 2023, sans l'historique antérieur |
| Maintenance | Plus d'administrateur depuis 2023, pas de mise à jour depuis | Maintenue par un alternant bientôt en fin de contrat |
| Autres usages | Utilisée aussi par une **autre application critique** | Réservée aux services Data |
| Accès | `localhost:5432`, utilisateur `livraison`, table `public.orders` | `localhost:27017`, sans authentification, collection `orders` |

Un fait est décisif : MongoDB a été créée précisément parce que des requêtes d'analyse **cassaient la base de production**.

## Critères de décision

1. **Ne pas mettre en danger la production.** Une panne de PostgreSQL touche l'ERP et une application critique.
2. **Qualité et homogénéité des données d'entraînement.** Un modèle entraîné sur des schémas mélangés apprend du bruit.
3. **Fraîcheur des données.** Le réentraînement doit voir les nouvelles commandes.
4. **Volume d'historique** suffisant pour entraîner et évaluer.
5. **Pérennité et exploitabilité** de la solution.
6. **Adéquation au contrat `OrderRepository`**, y compris `save` (écriture).

## Options étudiées

### Option A : PostgreSQL (base de production)

Avantages :
- Historique complet depuis 2015, donc le volume maximal.
- Source de vérité : aucune latence d'ETL.
- Modèle relationnel avec un schéma typé, proche des champs d'`OrderEntity`.

Inconvénients :
- Les requêtes d'entraînement (`get_all` : lecture complète de la table) ajoutent une charge sur une base partagée avec l'ERP et une application critique. C'est exactement le scénario qui a déjà provoqué des incidents.
- `save` écrirait dans la base de production. Une erreur de l'application pourrait corrompre des données dont dépend l'ERP.
- L'historique couvre trois versions de schéma (2015, 2017, 2023). Il faudrait nettoyer et réaligner les données d'avant 2023, sans documentation et sans administrateur pour l'expliquer.
- La base n'est plus maintenue depuis 2023 : pas de correctifs, et personne pour arbitrer un index, un droit ou un incident. Ajouter un consommateur augmente le risque sans responsable pour le gérer.

### Option B : MongoDB (base analytique)

Avantages :
- Base **dédiée aux usages Data**. Lire et écrire n'a aucun effet sur la production (flux unilatéral PostgreSQL → MongoDB). C'est la bonne pratique « base analytique » : les services Data ne touchent pas à la base de production.
- Données alimentées **en temps réel** par l'ETL, donc assez fraîches pour le réentraînement.
- Données uniquement postérieures à 2023, donc **alignées sur le dernier schéma** : pas de migration des anciennes versions à écrire. Le simulateur ERP fourni le confirme : dans PostgreSQL, `weekend` est vide avant juillet 2015 et `preparation_time_min` est vide avant juillet 2017. Dans MongoDB, toutes les colonnes sont renseignées.
- Modèle document (JSON) : une commande correspond à un document, ce qui se convertit directement en `OrderEntity` avec `pymongo`.

Inconvénients :
- Historique limité à 2023 et après.
- Maintenance fragile : l'alternant part bientôt.
- Aucune authentification : n'importe quel processus du réseau peut lire ou modifier les données.
- Dépendance à l'ETL : s'il s'arrête, les données vieillissent sans alerte.
- Schéma non imposé : un document mal formé peut arriver sans erreur à l'insertion.

### Option C : autre source

Trois variantes ont été envisagées :

- **Réplique en lecture de PostgreSQL** dédiée à la Data : protège la production des requêtes d'entraînement, mais garde les trois schémas historiques, et créer une réplique sur une base que personne n'administre plus depuis 2023 est un projet à part entière.
- **API ou export de l'ERP** : passe par l'éditeur, mais l'ERP Pro 2015 n'expose pas d'API documentée ; un export périodique (CSV) retarde les données et ne permet pas le temps réel.
- **Capture de changements (CDC, Debezium → Kafka)** vers une base propre à l'application : la solution de référence à grande échelle, mais elle double l'ETL existant et ajoute un cluster à exploiter, pour un besoin que la base analytique couvre déjà.

Aucune n'apporte assez par rapport à l'option B pour justifier son coût aujourd'hui. La CDC reste l'évolution naturelle si l'ETL existant devient un point de faiblesse.

## Décision

**Nous intégrons les données depuis MongoDB**, base `livraison_express`, collection `orders`, au moyen d'une implémentation `MongoOrderRepository` d'`OrderRepository` (bibliothèque `pymongo`).

Le premier critère l'emporte : le gain d'historique de PostgreSQL ne justifie pas de faire peser un risque sur la production et sur une application critique, surtout sans administrateur pour réagir en cas d'incident. Par ailleurs, la limite d'historique de MongoDB est en partie un avantage : les données d'avant 2023 suivent des schémas obsolètes et seraient de toute façon coûteuses à exploiter correctement.

## Conséquences

### Positives

- Aucune charge et aucune écriture de l'application sur la base de production.
- Données d'entraînement homogènes (un seul schéma) et rafraîchies en continu.
- Le domaine ne change pas : seule une classe d'infrastructure est ajoutée. Les tests unitaires continuent d'utiliser `InMemoryOrderRepository`.

### Négatives et mesures associées

| Risque | Mesure |
|---|---|
| Historique court (depuis 2023) | Vérifier le volume et l'équilibre des classes avant chaque entraînement. Si besoin, demander une reprise ponctuelle de l'historique **depuis la production vers MongoDB, via l'ETL**, et non une lecture directe par l'application. |
| Départ de l'alternant | Documenter la base dans le dépôt : `docker-compose` de test et de prod, configuration et procédure de restauration. Signaler le besoin d'un responsable à l'équipe. |
| Pas d'authentification | Ne pas exposer le port 27017 hors du réseau Docker. Passer l'URI par variable d'environnement (`MONGO_URI`), jamais en dur. Activer l'authentification en prod dès que possible, sans changement de code puisque l'URI suffit. |
| Données mal formées (schéma libre) | **Ne pas faire confiance aux données** : valider chaque document à la lecture (types, champs obligatoires, valeurs plausibles) et écarter les documents invalides avec un log. Les erreurs `pymongo` sont traduites en exceptions du domaine (`domain/exceptions.py`). |
| ETL arrêté, données qui vieillissent | Journaliser au moment de l'entraînement la date de la commande la plus récente et le nombre de documents (`count`), puis alerter si les données ne progressent plus. |
| Latence de l'ETL | Acceptée : l'entraînement est un traitement par lot, il n'a pas besoin de la seconde près. |
| L'ERP ne fournit pas l'étiquette `express_eligible` | Étiquette **simulée** par une règle métier (`domain/labeling.py`), adaptée aux catégories et échelles de l'ERP (`clear/rain/wind/snow`, `centre/suburb/rural`, capacité 5-50). Le tirage est fixé par `order_id`, donc reproductible, et donne environ 57 % de commandes éligibles. Si un document porte une vraie étiquette, elle est prioritaire. Le modèle apprend la règle et non la réalité : à remplacer dès que des étiquettes réelles existent. |

### Hors périmètre

- L'accès à la base n'est **pas** ajouté à la CI/CD. Les tests de la pipeline restent sans base de données.
- L'orchestration du réentraînement (cadence, déclenchement) fera l'objet d'une décision séparée.

## Révision

Cette décision est à revoir dans deux cas :
- un administrateur reprend PostgreSQL et met en place une **réplique en lecture** dédiée aux usages Data, qui offrirait l'historique complet sans risque pour la production ;
- MongoDB perd tout responsable sans remplaçant.
