# ADR-0014 — Notification temps réel des commandes express : Server-Sent Events

**Statut :** Accepté
**Date :** 08/12/2026

## Contexte

Un logisticien veut être **prévenu dès qu'une commande express arrive**, pour organiser la préparation et l'enlèvement. Les commandes arrivent dans la base analytique MongoDB par l'ETL (quelques secondes après l'ERP), ou passent directement par `POST /predict`. Deux décisions sont à prendre : comment **détecter** les nouvelles commandes, et comment les **pousser** au logisticien.

## Options considérées

### Détection

* **Change streams MongoDB** : notification native, mais ils exigent un replica set, que la base analytique n'a pas.
* **Kafka entre l'ETL et l'application** : la solution de référence à grande échelle, mais elle impose de modifier l'ETL de l'entreprise (hors périmètre) et ajoute un cluster à exploiter.
* **Lecture incrémentale par `_id`** : toutes les 2 s, on lit les documents d'`_id` supérieur à la dernière position. L'`_id` est un ObjectId qui croît avec l'insertion, la requête passe par l'index et rien n'est à installer.

### Diffusion

* **WebSocket** : bidirectionnel, ce qui est inutile ici. Il faut aussi une gestion de reconnexion côté client.
* **Webhook vers un outil tiers** : demande un récepteur chez le logisticien.
* **Server-Sent Events (SSE)** : flux HTTP à sens unique. La reconnexion est automatique dans le navigateur (`EventSource`), il fonctionne derrière les proxys et le TLS existants, et il ne demande aucune dépendance.

## Décision

**Lecture incrémentale par `_id` + SSE.**

* `OrderFeed` ([abstraction](../../src/livraison_express_lite/infrastructure/order_feed.py)) a une implémentation MongoDB et une implémentation en mémoire.
* `ExpressWatcher` lit le flux, évalue chaque commande avec le modèle en service et publie les éligibles. Il démarre **après** la dernière commande existante : pas d'historique rejoué.
* `ExpressBroadcaster` (pub/sub en mémoire) donne à chaque abonné une file bornée : un client lent perd ses plus vieux événements au lieu de faire grossir la mémoire.
* `GET /stream/express` (SSE) et `GET /logisticien` : la page web affiche la liste en direct et peut déclencher les notifications du navigateur.

## Conséquences

* **Latence.** Une commande est notifiée au plus `STREAM_POLL_SECONDS` (2 s) après son arrivée dans MongoDB.
* **Minimisation.** L'événement ne contient que ce qui sert au logisticien (identifiant, zone, distance, poids, temps de préparation, probabilité), ni montant ni type de client ([RGPD](../rgpd.md)).
* **Une seule instance.** Le broadcaster vit dans le processus de l'API. Avec plusieurs répliques, chacune lirait le flux et ne servirait que ses propres abonnés : il faudra alors un bus partagé (Redis pub/sub, Azure Web PubSub). C'est le point à revoir avec l'option Container Apps (ADR-0012).
* **Authentification.** Le flux, comme l'API, n'a pas encore d'authentification ([ADR-0007](0007-securisation.md)) : il ne doit pas être exposé publiquement en l'état.
* **Tests.** Les tests unitaires couvrent le watcher, le broadcaster et le format SSE. Le smoke test de la CI vérifie le flux de bout en bout : un abonné reçoit la commande express postée.
