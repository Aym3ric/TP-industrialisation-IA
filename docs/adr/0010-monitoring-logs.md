# ADR-0010 — Solution de monitoring (logs) : sortie standard, puis Grafana Loki

**Statut :** Accepté — partiellement mis en œuvre (logs sur la sortie standard, niveau configurable, rotation Docker) ; format JSON et centralisation Loki planifiés
**Date :** 08/12/2026

Série observabilité : [métriques](0008-monitoring-metriques.md), [traces](0009-monitoring-traces.md), **logs** (cet ADR), [performance du modèle](0011-monitoring-performance-ml.md).

## Contexte

Les métriques signalent un incident ; les logs l'expliquent (exception, modèle introuvable, MongoDB refusée, commande rejetée). Le système produit des logs à plusieurs endroits :

| Source | Contenu |
|---|---|
| API (`uvicorn` + `logging`) | démarrage, chargement du modèle, erreurs, journal d'accès HTTP |
| Job `train` | données lues, métriques de validation, run MLflow, écriture de l'artefact |
| Flux temps réel | lecture de MongoDB, erreurs et reprises |
| Airflow | une trace par tâche et par exécution du DAG |
| MongoDB, Prometheus, Grafana | logs de service |

Aujourd'hui, chaque processus Python écrit du **texte** sur la sortie standard (`asctime | level | logger | message`, niveau `LOG_LEVEL`). Docker les garde dans des fichiers JSON tournants (`json-file`, 3 × 10 Mo par conteneur, [docker-compose.prod.yml](../../docker-compose.prod.yml)). On les lit avec `docker compose logs` sur la VM : pas de recherche transverse, pas d'historique au-delà de la rotation, et ils disparaissent avec le conteneur.

Contraintes : les logs peuvent contenir des données personnelles (adresse IP dans le journal d'accès, identifiants de commande) : rétention limitée et contenu maîtrisé ([rgpd.md](../rgpd.md)). Budget et mémoire de la VM limités ([budget](../budget.md)).

## Options considérées

* **Option A. Statu quo** : sortie standard + `json-file` + `docker compose logs`
  * **Avantages :** rien à installer ; 12-factor (l'application ne gère ni fichier ni rotation).
  * **Inconvénients :** accès SSH obligatoire, pas de recherche sur plusieurs conteneurs, historique de quelques jours au mieux, texte difficile à filtrer.
* **Option B. Grafana Loki + Grafana Alloy**
  * **Avantages :** Alloy lit les logs des conteneurs Docker sans toucher aux applications ; Loki n'indexe que les étiquettes (service, niveau), d'où une empreinte faible (~200 Mo de RAM). Consultation dans le **même Grafana** que les métriques, à côté des courbes, avec lien vers les traces par `trace_id`. Rétention configurable.
  * **Inconvénients :** deux conteneurs de plus ; recherche plein texte moins rapide qu'un index complet.
* **Option C. Elasticsearch / OpenSearch + Kibana (ELK)**
  * **Avantages :** recherche plein texte puissante, très répandu.
  * **Inconvénients :** gourmand (2 à 4 Go de RAM pour Elasticsearch seul), une interface de plus, exploitation lourde pour le volume en jeu.
* **Option D. Azure Monitor Logs (Log Analytics)**
  * **Avantages :** managé, natif sur Container Apps, requêtes KQL.
  * **Inconvénients :** n'existe pas dans la phase actuelle (VM), facturé au Go ingéré.

## Décision

1. **Les applications écrivent sur la sortie standard, jamais dans des fichiers** (en place). Le niveau se règle par `LOG_LEVEL` : `INFO` en production, `DEBUG` seulement en dev.
2. **Format JSON structuré en production** (une ligne = un objet) : `timestamp`, `level`, `logger`, `message`, `request_id` et `trace_id` ([ADR-0009](0009-monitoring-traces.md)), `model_version`. Le format texte reste celui du dev (`LOG_FORMAT=text|json`).
3. **Rotation par Docker** sur tous les conteneurs (en place) : protège le disque de la VM, quoi qu'il arrive à la collecte.
4. **Centralisation avec Grafana Alloy + Loki (option B)** dans la surcouche [docker-compose.monitoring.yml](../../docker-compose.monitoring.yml) : Alloy découvre les conteneurs du projet par le socket Docker, au travers d'un proxy limité à la lecture (`CONTAINERS=1`, `POST=0`), distinct de celui d'Airflow qui peut redémarrer l'API, étiquette par service et niveau, et envoie à Loki ; Loki est provisionné comme source de données de Grafana.
5. **Rétention de 30 jours** dans Loki (assez pour analyser un incident après coup), puis purge automatique.
6. **Contenu maîtrisé** : jamais le corps d'une requête ni les caractéristiques d'une commande au niveau `INFO` ou au-dessus ; jamais de secret ni de chaîne de connexion. Le journal d'accès `uvicorn` (qui contient l'IP du client) est conservé pour la sécurité, dans la même limite de 30 jours.
7. **Alertes sur les logs** : une règle Loki sur une rafale d'erreurs (`level="ERROR"`, plus de 10 en 5 min), en complément des alertes de métriques.

Sur la cible managée, la sortie standard des conteneurs part dans Log Analytics sans changer le code : seul le point 4 est remplacé.

## Mise en œuvre

| Élément | État |
|---|---|
| Sortie standard, `LOG_LEVEL` | ✅ `Core.configure_logging` |
| Rotation Docker | ✅ ancre `x-logging` de `docker-compose.prod.yml` |
| Pas de donnée de commande en `INFO` | ✅ le détail d'une prédiction n'est journalisé qu'en `DEBUG` |
| Format JSON, `request_id` | ⏳ formateur JSON maison (sans dépendance) dans `configure_logging` |
| Alloy + Loki + source Grafana + règle d'alerte | ⏳ surcouche monitoring |

## Conséquences

* **Un seul endroit pour enquêter** : la même page Grafana montre la courbe d'erreurs, les logs de la minute concernée et, à terme, la trace.
* **Pas de dépendance applicative** : la collecte est externe ; l'application ne connaît ni Loki ni Alloy.
* **Accès au socket Docker** : Alloy ne voit le socket qu'au travers d'un proxy en lecture seule ; il ne peut ni démarrer, ni arrêter, ni inspecter les secrets d'un autre conteneur au-delà de ses logs et métadonnées.
* **Recherche plein texte limitée** : suffisante pour quelques Go par mois ; au-delà, ou pour de l'audit de sécurité, Log Analytics (cible) ou ELK seraient à reconsidérer.
* **Logs Airflow** : restent dans Airflow (une vue par tâche), qui reste l'outil de diagnostic du réentraînement.
