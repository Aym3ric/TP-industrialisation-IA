"""`OrderFeed` en mémoire : pour les tests et le développement sans MongoDB."""

from __future__ import annotations

from ....domain.entities import OrderEntity
from ...order_feed import OrderFeed


class InMemoryOrderFeed(OrderFeed):
    """File de commandes en mémoire ; la position est l'index de la dernière lue."""

    def __init__(self) -> None:
        self._orders: list[OrderEntity] = []

    def push(self, order: OrderEntity) -> None:
        """Simule l'arrivée d'une commande."""
        self._orders.append(order)

    def latest_position(self) -> str | None:
        return str(len(self._orders) - 1) if self._orders else None

    def read_after(
        self, position: str | None, limit: int = 100
    ) -> tuple[list[OrderEntity], str | None]:
        start = 0 if position is None else int(position) + 1
        batch = self._orders[start : start + limit]
        if not batch:
            return [], position
        return batch, str(start + len(batch) - 1)
