# Conformité : RGPD et règlement européen sur l'IA

Analyse du traitement « prédiction d'éligibilité à la livraison express » au regard du RGPD (règlement UE 2016/679) et de l'AI Act (règlement UE 2024/1689), avec les mesures **effectivement mises en œuvre** dans le dépôt. Ce document sert de base à la fiche du registre des traitements. Il doit être validé par le ou la DPO de l'entreprise. Les choix d'architecture qui en découlent sont résumés dans l'[ADR-0013](adr/0013-donnees-personnelles.md).

## 1. Données traitées

| Donnée | Exemple | Nature |
|---|---|---|
| `order_id` | `ERP-00012345` | **identifiant pseudonyme** : il ne nomme personne, mais l'ERP permet de remonter au client |
| `order_date`, `hour`, `day_of_week`, `weekend` | 2026-12-08, 14 h | horodatage de la commande |
| `distance_km`, `delivery_zone` | 3,5 km, `centre` | localisation **grossière** (zone sur 3 valeurs, distance à l'entrepôt), jamais l'adresse |
| `order_value_eur`, `weight_kg`, `stock_available`, `preparation_time_min` | 89,90 €, 2,4 kg | caractéristiques de la commande |
| `customer_type` | `individual` / `business` | segment, sans identité |
| `carrier_capacity`, `weather` | 45, `rain` | contexte logistique, non personnel |

**Aucun** nom, adresse, e-mail, téléphone, moyen de paiement ni donnée sensible (art. 9) n'est collecté. L'application ne reçoit que ce dont le modèle a besoin. Le contrat de données est codé dans `OrderEntity` et validé par `_OrderDocument` : tout champ supplémentaire envoyé par l'ETL est **ignoré** à la lecture (`extra="ignore"`).

**Qualification.** Comme `order_id` permet une ré-identification via l'ERP, ces données sont des **données personnelles pseudonymisées** pour les commandes de particuliers. Le RGPD s'applique (considérant 26).

## 2. Finalité, base légale, décision automatisée

- **Finalité** : décider si une commande peut être livrée en express et prévenir les logisticiens. Secondairement, réentraîner le modèle sur l'historique.
- **Base légale** : exécution du contrat de vente et de livraison (art. 6.1.b) pour la prédiction ; **intérêt légitime** (art. 6.1.f) pour le réentraînement, qui améliore la fiabilité des promesses de livraison. La mise en balance est favorable : données pseudonymisées, sans impact juridique, attentes raisonnables du client.
- **Décision automatisée (art. 22).** La décision porte sur une **option de livraison**, pas sur l'accès à un service ou à un droit. Elle ne produit pas d'effet juridique ni d'effet « significatif » au sens de l'article 22. Mesures retenues malgré tout :
  - la décision est **transmise à un humain**, le logisticien (page `/logisticien`), qui organise la livraison ;
  - chaque décision porte sa **probabilité** et la **version du modèle** (`model_version`) : elle est traçable et explicable (régression logistique, coefficients lisibles) ;
  - le client conserve la livraison standard ; l'information sur la logique de décision figure dans la politique de confidentialité.

## 3. Minimisation et cloisonnement, par composant

| Composant | Ce qu'il voit | Mesure |
|---|---|---|
| API `/predict` | une commande | aucune écriture en base ; les logs ne contiennent ni le corps de la requête ni l'`order_id` (niveau INFO) |
| Flux temps réel `/stream/express` | commandes express | événement réduit au besoin du logisticien : **ni montant, ni type de client** (`express_event`, testé) |
| Monitoring (Prometheus, Grafana) | agrégats | métriques par route et par décision, **jamais** par commande ; exporter MongoDB avec le rôle `clusterMonitor` (statistiques sans accès aux documents) ; télémétrie Grafana désactivée |
| MLflow | métriques et modèle | aucun jeu de données enregistré, seulement les paramètres, les métriques et l'artefact |
| Modèle `.joblib` | coefficients | une régression logistique sur 12 variables ne mémorise pas les commandes individuelles |
| CI/CD, GitHub | code, images | **aucune donnée réelle** : les tests utilisent un jeu synthétique figé (`seed`) |

## 4. Durées de conservation

| Donnée | Durée | Mise en œuvre |
|---|---|---|
| Commandes (base analytique) | **3 ans** après la commande (prescription commerciale ; profondeur utile au réentraînement) | **index TTL** `rgpd_retention` sur `order_date`, créé par [mongo/init-app-user.js](../mongo/init-app-user.js) : MongoDB purge en continu. Durée réglable (`MONGO_RETENTION_DAYS`) |
| Modèles entraînés | tant qu'ils sont en service + 1 version de retour arrière | volume `models` remplacé à chaque entraînement |
| Métriques Prometheus | 15 jours | `--storage.tsdb.retention.time=15d` |
| Logs des conteneurs | ~30 Mo par service | rotation `json-file` 3 × 10 Mo |

Sur un volume MongoDB existant (créé avant l'index), créer l'index une fois :

```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml exec mongodb \
  mongosh -u "$MONGO_ROOT_USER" -p --authenticationDatabase admin livraison_express \
  --eval 'db.orders.createIndex({order_date: 1}, {name: "rgpd_retention", expireAfterSeconds: 1095 * 86400})'
```

## 5. Sécurité (art. 32)

Le détail est dans [ADR-0007](adr/0007-securisation.md) et dans le README (section Docker). En résumé :

- **Hébergement en UE** : Azure France Central ([ADR-0004](adr/0004-hebergement-cloud.md)). GitHub (sous-traitant pour le code et les images) ne reçoit aucune donnée personnelle.
- **Secrets** hors du dépôt et des images : `.env.prod` sur le serveur, secrets d'environnement GitHub, `GITHUB_TOKEN` éphémère.
- **Moindre privilège** : compte MongoDB applicatif limité à `livraison_express`, compte de supervision sans lecture des documents, proxy Docker restreint pour Airflow.
- **Exposition réseau** : MongoDB n'est jamais publiée ; les ports de l'API, de Grafana et de Prometheus sont liés à `127.0.0.1` ; l'accès distant passe par un reverse proxy TLS.
- **Conteneurs** : non-root, système de fichiers en lecture seule, `cap_drop: ALL`, `no-new-privileges`, image scannée par Trivy en CI.
- **Validation des entrées** : schéma pydantic à l'API, contrat de données à la lecture MongoDB.
- **Écart connu** : l'API et le flux n'ont **pas encore d'authentification**. C'est bloquant pour une exposition hors du réseau interne ; prévu via API Management ou un reverse proxy OIDC (ADR-0007).

## 6. Droits des personnes

L'**ERP est la source de vérité** : les demandes d'accès, de rectification, d'effacement ou d'opposition sont traitées par le service client dans l'ERP.

- **Effacement** : la suppression dans l'ERP doit être propagée par l'ETL à MongoDB. À vérifier avec l'équipe ETL, car l'ETL actuel est unilatéral et pourrait ne propager que les insertions. À défaut, suppression manuelle : `db.orders.deleteOne({order_id: "…"})`. Le modèle n'a pas à être réentraîné immédiatement : il ne contient pas la commande, et le prochain entraînement l'exclura.
- **Accès** : les données de la base analytique sont un sous-ensemble de celles de l'ERP ; l'export de l'ERP suffit.
- **Opposition au réentraînement** : exclure l'`order_id` de la base analytique, ce qui l'exclut aussi du flux temps réel.

## 7. AIPD et AI Act

- **Analyse d'impact (AIPD, art. 35)** : non requise *a priori*. Aucun des critères de la liste de la CNIL n'est réuni en nombre suffisant : pas de donnée sensible, pas de personne vulnérable, pas d'effet juridique, pas de croisement de sources, pas de surveillance systématique. À réévaluer si de nouvelles variables sont ajoutées (adresse exacte, historique du client).
- **AI Act** : le système n'entre dans aucun cas de l'annexe III (pas de crédit, d'emploi, d'éducation ni de service essentiel). C'est un **système à risque minimal**, sans obligation spécifique. Bonnes pratiques retenues malgré tout : documentation du modèle (model card, `GET /model`), journalisation des versions, surveillance de la dérive ([ADR-0011](adr/0011-monitoring-performance-ml.md)), supervision humaine par le logisticien.

## 8. Fiche du registre des traitements (art. 30)

| Rubrique | Contenu |
|---|---|
| Traitement | Prédiction d'éligibilité à la livraison express |
| Responsable | l'entreprise (service logistique) ; DPO à désigner |
| Finalités | décision de mode de livraison ; notification des logisticiens ; amélioration du modèle |
| Personnes concernées | clients (particuliers et professionnels) |
| Catégories de données | identifiant de commande pseudonyme, caractéristiques de la commande, zone de livraison grossière |
| Destinataires | logisticiens internes ; aucun tiers |
| Sous-traitants | Microsoft Azure (hébergement, UE) ; GitHub (code uniquement, aucune donnée personnelle) |
| Transferts hors UE | aucun pour les données personnelles |
| Conservation | 3 ans (TTL) ; métriques 15 jours |
| Sécurité | section 5 |
