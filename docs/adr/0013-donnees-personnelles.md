# ADR-0013 — Identification des données personnelles et prise en compte dans l'architecture

**Statut :** Accepté — mis en œuvre (minimisation, TTL, cloisonnement), sauf l'authentification de l'API ([ADR-0007](0007-securisation.md)) ; analyse complète dans [docs/rgpd.md](../rgpd.md), à valider par le ou la DPO
**Date :** 10/12/2026

## Contexte

L'application lit les commandes de la base analytique MongoDB (ADR-0006), prédit leur éligibilité à l'express et prévient les logisticiens. Il faut savoir **quelles données sont personnelles** au sens du RGPD, et en tirer des règles d'architecture : quelles données entrent, où elles vont, combien de temps elles restent, qui les voit.

Inventaire des données manipulées :

| Donnée | Personnelle ? | Justification |
|---|---|---|
| `order_id` | **Oui, pseudonyme** | ne nomme personne, mais l'ERP permet de remonter au client (considérant 26) |
| `order_date`, `hour`, `day_of_week`, `weekend` | Oui, rattachée à `order_id` | habitudes d'achat d'un client identifiable |
| `distance_km`, `delivery_zone` | Oui, rattachée à `order_id` | localisation **grossière** (3 zones, distance à l'entrepôt), jamais l'adresse |
| `order_value_eur`, `weight_kg`, `preparation_time_min`, `stock_available` | Oui, rattachée à `order_id` | caractéristiques de l'achat |
| `customer_type` | Oui, rattachée à `order_id` | segment `individual` / `business`, sans identité |
| `weather`, `carrier_capacity` | Non | contexte logistique |
| Prédiction (probabilité, décision, version du modèle) | Oui si reliée à `order_id` | décision concernant la commande d'une personne |
| Adresse IP du client HTTP | Oui | journal d'accès de l'API |
| Métriques Prometheus, coefficients du modèle | Non | agrégats ; une régression logistique ne mémorise pas les commandes |

Aucun nom, adresse, e-mail, téléphone, moyen de paiement ni donnée sensible (article 9). Les commandes de professionnels (`business`) ne sont pas des données personnelles, mais elles ne sont pas distinguées dans le traitement : la règle la plus stricte s'applique à toutes.

## Options considérées

* **Option A. Copier toute la commande de l'ERP** (y compris nom, adresse) et filtrer au besoin
  * **Avantage :** aucune donnée manquante pour un futur modèle.
  * **Inconvénients :** contraire à la minimisation (article 5.1.c) ; chaque composant devient porteur de données directement identifiantes ; une AIPD deviendrait probablement obligatoire.
* **Option B. Anonymiser** (supprimer `order_id` à la lecture)
  * **Avantage :** les données sortent du champ du RGPD.
  * **Inconvénients :** plus de lien avec l'ERP : impossible de rattacher une vraie étiquette de livraison (ADR-0011), de propager un effacement ou de notifier le logisticien d'une commande précise. Avec la date, la zone et le montant, la ré-identification reste possible : ce serait une anonymisation de façade.
* **Option C. Données pseudonymisées et minimisées, protection intégrée à l'architecture** (*privacy by design*, article 25)
  * **Avantages :** garde le lien utile (`order_id`) ; chaque composant ne reçoit que ce dont il a besoin ; la conservation est bornée par la base elle-même.
  * **Inconvénients :** le RGPD s'applique pleinement : base légale, durée de conservation, droits des personnes et sécurité à assurer.

## Décision

**Option C.** Les données de commande sont traitées comme des **données personnelles pseudonymisées**, avec ces règles d'architecture :

| Règle | Mise en œuvre |
|---|---|
| **Contrat de données fermé** : seules les 13 variables utiles entrent dans l'application | `OrderEntity` + validation `_OrderDocument` (`extra="ignore"`) : tout champ supplémentaire de l'ETL est écarté à la lecture |
| **Aucune donnée réelle hors production** | CI, tests et démo utilisent un jeu synthétique figé (`seed`) ; GitHub ne reçoit ni données ni modèles de production |
| **Minimisation par composant** | flux temps réel réduit au besoin du logisticien, **sans montant ni type de client** (`express_event`, testé) ; Prometheus ne stocke que des agrégats, jamais par commande ; exporter MongoDB en rôle `clusterMonitor`, sans lecture des documents ; MLflow ne garde aucun jeu de données |
| **Conservation bornée par la base** | index TTL `rgpd_retention` : purge automatique des commandes de plus de **3 ans** (`MONGO_RETENTION_DAYS`) ; métriques 15 jours ; logs en rotation, 30 jours au plus une fois centralisés ([ADR-0010](0010-monitoring-logs.md)) |
| **Logs sans contenu de commande** | au niveau `INFO`, ni corps de requête ni caractéristiques ; le détail d'une prédiction n'est journalisé qu'en `DEBUG` (jamais en production) |
| **Hébergement en UE** | Azure France Central ([ADR-0004](0004-hebergement-cloud.md)) ; aucun transfert hors UE de données personnelles |
| **Moindre privilège et cloisonnement** | compte MongoDB applicatif limité à `livraison_express` ; MongoDB jamais publiée ; ports liés à `127.0.0.1` ; conteneurs non-root, lecture seule ([ADR-0007](0007-securisation.md)) |
| **Humain dans la boucle** | la décision est transmise au logisticien avec sa probabilité et la version du modèle : traçable, explicable (coefficients lisibles), sans effet juridique (article 22) |
| **ERP source de vérité pour les droits** | accès, rectification et effacement traités dans l'ERP et propagés par l'ETL ; à défaut, suppression par `order_id` dans MongoDB |

Base légale : exécution du contrat de livraison (article 6.1.b) pour la prédiction ; intérêt légitime (article 6.1.f) pour le réentraînement. Le système est à **risque minimal** au sens de l'AI Act (hors annexe III). Une AIPD n'est pas requise *a priori*. Le détail, la fiche du registre des traitements et la procédure de création de l'index TTL sur une base existante sont dans [docs/rgpd.md](../rgpd.md).

## Conséquences

* **Toute nouvelle variable passe par une revue.** Ajouter une donnée (adresse exacte, historique du client) modifie le contrat `OrderEntity`, donc fait l'objet d'une PR, d'une mise à jour de [rgpd.md](../rgpd.md) et d'une réévaluation de l'AIPD ([CONTRIBUTING](../../CONTRIBUTING.md)).
* **L'historisation des prédictions** (niveau 4 de l'ADR-0011) crée un nouveau traitement : même TTL que `orders`, inscription au registre.
* **Le réentraînement perd l'historique de plus de 3 ans** : accepté, la saisonnalité tient sur 3 ans et les données plus anciennes suivent un schéma obsolète (ADR-0006).
* **Écarts connus** : l'API n'a pas encore d'authentification, ce qui bloque une exposition hors du réseau interne ([ADR-0007](0007-securisation.md)). La propagation des effacements par l'ETL reste à confirmer avec l'équipe ETL.
