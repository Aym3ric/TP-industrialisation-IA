"""Erreurs du domaine.

Les implémentations d'`OrderRepository` traduisent les erreurs de leur bibliothèque
(pymongo, psycopg...) en ces exceptions : la couche application ne connaît jamais
l'infrastructure.
"""


class OrderRepositoryError(Exception):
    """Erreur générique du dépôt de commandes."""


class OrderRepositoryUnavailableError(OrderRepositoryError):
    """Le support de stockage est injoignable ou a refusé l'opération."""


class InvalidOrderError(OrderRepositoryError):
    """Une commande ne respecte pas le contrat attendu (champ manquant, valeur absurde...)."""
