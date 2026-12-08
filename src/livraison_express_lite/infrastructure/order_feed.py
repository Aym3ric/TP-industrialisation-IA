"""Abstraction : le flux des commandes qui arrivent, dans leur ordre d'arrivée.

Différent d'`OrderRepository` : le dépôt répond à « donne-moi les commandes » (lot,
entraînement), le flux répond à « qu'est-ce qui est arrivé depuis la dernière fois ? »
(temps réel, notification des logisticiens).

Une position est un curseur opaque (chaîne) : l'appelant la conserve et la renvoie
au prochain appel. Il ne fait aucune hypothèse sur son contenu (`_id` MongoDB, offset
Kafka, index en mémoire…), ce qui permet de changer de technologie de flux sans
toucher au service de notification.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..domain.entities import OrderEntity


class OrderFeed(ABC):
    """Lecture incrémentale des nouvelles commandes."""

    @abstractmethod
    def latest_position(self) -> str | None:
        """Position de la dernière commande arrivée (`None` si le flux est vide).

        Sert de point de départ : un logisticien qui se connecte veut les commandes
        à venir, pas tout l'historique.
        """
        raise NotImplementedError

    @abstractmethod
    def read_after(
        self, position: str | None, limit: int = 100
    ) -> tuple[list[OrderEntity], str | None]:
        """Commandes arrivées après `position`, dans l'ordre d'arrivée.

        Args:
            position: curseur renvoyé par l'appel précédent (`None` = depuis le début).
            limit: nombre maximal de commandes renvoyées en un appel.

        Returns:
            Les commandes valides et la nouvelle position à conserver. Les documents
            invalides sont sautés (la position avance quand même).
        """
        raise NotImplementedError
