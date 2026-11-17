"""Étiquette d'éligibilité express **simulée** pour les commandes de l'ERP (voir ADR-0006).

L'ERP ne fournit pas l'étiquette `express_eligible` : une commande ne dit pas si elle
était éligible à l'express. Faute de vérité terrain, on la calcule avec une règle
métier, sur le modèle du générateur de dev (`order_generator.py`), adaptée aux
catégories et aux échelles de l'ERP.

C'est un **substitut** : le modèle apprend cette règle, pas la réalité. Dès que les
étiquettes réelles existent (champ `express_eligible` présent dans les documents),
elles sont utilisées à la place.
"""

from __future__ import annotations

import math
import random

from .entities import OrderEntity

ZONE_PENALTY = {"centre": 0.0, "suburb": 0.15, "rural": 0.45}
WEATHER_PENALTY = {"clear": 0.0, "rain": 0.10, "wind": 0.10, "snow": 0.25}
# Capacité transporteur : 5 à 50 dans l'ERP, ramenée sur 0-1 comme dans le générateur de dev
MAX_CARRIER_CAPACITY = 50.0


def express_probability(order: OrderEntity) -> float:
    """Probabilité d'éligibilité selon la règle métier simulée."""
    score = (
        2.0
        - 0.08 * order.distance_km
        - 0.035 * order.preparation_time_min
        - 0.035 * order.weight_kg
        - ZONE_PENALTY.get(order.delivery_zone, 0.45)
        - WEATHER_PENALTY.get(order.weather, 0.25)
        + 1.8 * order.stock_available
        + 1.3 * min(order.carrier_capacity / MAX_CARRIER_CAPACITY, 1.0)
        + 0.15 * (order.customer_type == "business")
        - 0.40 * order.weekend
        - 0.08 * max(order.hour - 18, 0)
    )
    return 1 / (1 + math.exp(-score))


def simulated_express_label(order: OrderEntity) -> int:
    """Tire l'étiquette 0/1 selon `express_probability`.

    Le tirage est graine par `order_id` : la même commande reçoit toujours la même
    étiquette, d'un entraînement à l'autre.
    """
    return int(random.Random(order.order_id).random() < express_probability(order))
