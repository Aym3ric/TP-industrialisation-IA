from dataclasses import replace

from src.livraison_express_lite.domain.labeling import (
    express_probability,
    simulated_express_label,
)


def test_etiquette_deterministe_par_commande(order):
    assert simulated_express_label(order) == simulated_express_label(order)
    assert simulated_express_label(order) in (0, 1)


def test_une_commande_difficile_est_moins_probable(order):
    difficile = replace(
        order, distance_km=40, delivery_zone="rural", weather="snow", stock_available=0
    )

    assert express_probability(difficile) < express_probability(order)
