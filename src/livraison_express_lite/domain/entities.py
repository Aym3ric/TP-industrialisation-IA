from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class OrderEntity:
    """Commande à évaluer : les 12 variables d'entrée du modèle et son identifiant.

    Attributes:
        hour: heure de la commande (0-23).
        day_of_week: jour de la semaine (0 = lundi … 6 = dimanche).
        weekend: 1 si samedi ou dimanche, sinon 0.
        distance_km: distance entrepôt → client.
        order_value_eur: montant de la commande.
        weight_kg: poids du colis.
        stock_available: 1 si tous les articles sont en stock, sinon 0.
        preparation_time_min: temps de préparation estimé.
        carrier_capacity: capacité disponible du transporteur.
        weather: météo (ERP : `clear`, `rain`, `wind`, `snow`).
        delivery_zone: zone de livraison (ERP : `centre`, `suburb`, `rural`).
        customer_type: segment client (ERP : `individual`, `business`).
        order_id: identifiant ERP ; aucune donnée nominative (voir docs/rgpd.md).
    """

    hour: int
    day_of_week: int
    weekend: int
    distance_km: float
    order_value_eur: float
    weight_kg: float
    stock_available: int
    preparation_time_min: float
    carrier_capacity: float
    weather: str
    delivery_zone: str
    customer_type: str
    order_id: str | None = None


@dataclass(frozen=True)
class PredictionEntity:
    """Résultat métier d'une prédiction d'éligibilité.

    Attributes:
        express_eligible: décision booléenne (probabilité ≥ seuil).
        decision: la même décision, en clair (`oui` / `non`).
        probability: probabilité de la classe « éligible », entre 0 et 1.
        model_version: version du modèle qui a produit la décision (traçabilité).
        prediction_timestamp: horodatage ISO 8601 UTC.
    """

    express_eligible: bool
    decision: str
    probability: float
    model_version: str
    prediction_timestamp: str

@dataclass(frozen=True)
class ModelEntity:
    """Métadonnées et métriques du modèle en service (cellule 55 du notebook).

    Déclaré dès la séance 1, et non en séance 3 comme le prévoyait le squelette :
    `FileModelRepository.save()` écrit `metrics.json` et `features.json` à partir de
    ces champs, donc `python -m livraison_express train` (définition de terminé de la
    séance 1) ne peut pas exister sans eux. La séance 3 ajoutera l'endpoint
    `GET /v1/model` qui les expose.

    Champs alignés champ pour champ sur le schéma `ModelEntity` de
    `docs/api/openapi.yml`. Les champs de la cellule 55 absents du contrat
    (`positive_class`, `training_rows`...) ne sont pas portés : le contrat fait foi,
    et YAGNI s'applique aux champs de réponse comme au code.
    """

    project: str
    model_version: str
    model_type: str
    task: str
    target: str
    threshold: float
    features: list[str]
    metrics: dict[str, float]
    trained_at: datetime | None = None
    limitations: list[str] = field(default_factory=list)
