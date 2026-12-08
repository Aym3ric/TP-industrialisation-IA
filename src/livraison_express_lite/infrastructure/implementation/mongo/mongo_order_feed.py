"""`OrderFeed` MongoDB : les nouvelles commandes de la base analytique, par `_id`.

L'ETL (ou le simulateur ERP) insère les commandes avec un `_id` ObjectId généré par
le serveur : il croît avec le temps d'insertion. Lire `_id > dernière position` par
ordre croissant donne donc les commandes arrivées depuis le dernier passage.

Pourquoi pas un *change stream* MongoDB ? Il exige un replica set, absent de la
base analytique actuelle. La lecture incrémentale toutes les quelques secondes
suffit pour notifier un logisticien, et elle passe par un index (`_id`). Le jour où
la base passe en replica set (Cosmos DB, ADR-0004), seule cette classe change.
"""

from __future__ import annotations

import logging
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.errors import PyMongoError

from ....domain.entities import OrderEntity
from ....domain.exceptions import InvalidOrderError, OrderRepositoryUnavailableError
from ...order_feed import OrderFeed
from .mongo_order_repository import COLLECTION, DEFAULT_DATABASE, _to_entity

logger = logging.getLogger(__name__)


class MongoOrderFeed(OrderFeed):
    """Lit les commandes insérées dans `orders` après une position donnée."""

    def __init__(self, collection: Any) -> None:
        # Collection injectée : les tests passent un double, la prod une collection pymongo.
        self._collection = collection

    @classmethod
    def from_url(cls, url: str) -> MongoOrderFeed:
        """Construit le flux depuis une URI `mongodb://hote:27017/livraison_express`."""
        client = MongoClient(url, serverSelectionTimeoutMS=5000, tz_aware=True)
        return cls(client.get_default_database(default=DEFAULT_DATABASE)[COLLECTION])

    def latest_position(self) -> str | None:
        try:
            last = self._collection.find_one({}, projection={"_id": 1}, sort=[("_id", DESCENDING)])
        except PyMongoError as error:
            raise OrderRepositoryUnavailableError("Lecture MongoDB impossible") from error
        return str(last["_id"]) if last else None

    def read_after(
        self, position: str | None, limit: int = 100
    ) -> tuple[list[OrderEntity], str | None]:
        query: dict[str, Any] = {}
        if position:
            try:
                query = {"_id": {"$gt": ObjectId(position)}}
            except InvalidId as error:
                raise ValueError(f"Position de flux invalide : {position!r}") from error

        orders: list[OrderEntity] = []
        try:
            documents = list(self._collection.find(query).sort("_id", ASCENDING).limit(limit))
        except PyMongoError as error:
            raise OrderRepositoryUnavailableError("Lecture MongoDB impossible") from error

        for document in documents:
            position = str(document["_id"])
            try:
                orders.append(_to_entity(document))
            except InvalidOrderError as error:
                logger.debug("Document ignoré dans le flux (_id=%s) : %s", position, error)
        return orders, position
