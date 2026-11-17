"""`OrderRepository` de production : la base analytique MongoDB (voir ADR-0006).

Base `livraison_express`, collection `orders`. La base est alimentée en temps réel
depuis PostgreSQL par l'ETL : écrire ici n'a aucun effet sur la production.

Un document = une commande, avec les champs d'`OrderEntity`, et l'étiquette
`express_eligible` (0/1) pour l'entraînement.

On ne fait **pas** confiance aux données : MongoDB n'impose aucun schéma, donc chaque
document est validé à la lecture. Un document invalide est écarté et journalisé,
il ne fait pas planter l'entraînement.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from ....domain.entities import OrderEntity
from ....domain.exceptions import InvalidOrderError, OrderRepositoryUnavailableError
from ...order_repository import OrderRepository

logger = logging.getLogger(__name__)

DEFAULT_DATABASE = "livraison_express"
COLLECTION = "orders"
LABEL_FIELD = "express_eligible"

Labeler = Callable[[OrderEntity], int]


class _OrderDocument(BaseModel):
    """Contrat d'un document `orders` : types et bornes plausibles de chaque champ."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    order_id: str = Field(min_length=1)
    hour: int = Field(ge=0, le=23)
    day_of_week: int = Field(ge=0, le=6)
    weekend: Literal[0, 1]
    distance_km: float = Field(ge=0)
    order_value_eur: float = Field(ge=0)
    weight_kg: float = Field(gt=0)
    stock_available: Literal[0, 1]
    preparation_time_min: float = Field(ge=0)
    # Ratio 0-1 dans le générateur de dev, 5-50 dans l'ERP : seule la borne basse est sûre
    carrier_capacity: float = Field(ge=0)
    weather: str = Field(min_length=1)
    delivery_zone: str = Field(min_length=1)
    customer_type: str = Field(min_length=1)


class MongoOrderRepository(OrderRepository):
    """Lit et écrit les commandes dans une collection MongoDB."""

    def __init__(self, collection: Any, labeler: Labeler | None = None):
        # La collection est injectée : les tests passent un double, la prod passe
        # une vraie collection pymongo (voir `from_url`).
        self._collection = collection
        # Calcule l'étiquette quand le document n'en porte pas (l'ERP n'en fournit pas).
        # Sans labeler, un document sans étiquette est écarté de l'entraînement.
        self._labeler = labeler

    @classmethod
    def from_url(cls, url: str, labeler: Labeler | None = None) -> MongoOrderRepository:
        """Construit le dépôt depuis une URI `mongodb://hote:27017/livraison_express`."""
        client = MongoClient(url, serverSelectionTimeoutMS=5000, tz_aware=True)
        database = client.get_default_database(default=DEFAULT_DATABASE)
        logger.info("Dépôt MongoDB configuré (base=%s, collection=%s)", database.name, COLLECTION)
        return cls(database[COLLECTION], labeler)

    def save(self, order: OrderEntity) -> None:
        if not order.order_id:
            raise InvalidOrderError("Impossible d'enregistrer une commande sans order_id")
        document = _to_document(order)
        try:
            # upsert sur order_id : enregistrer deux fois la même commande ne crée pas de doublon
            self._collection.replace_one({"order_id": order.order_id}, document, upsert=True)
        except PyMongoError as error:
            raise OrderRepositoryUnavailableError("Écriture MongoDB impossible") from error

    def get(self, order_id: str) -> OrderEntity | None:
        try:
            document = self._collection.find_one({"order_id": order_id})
        except PyMongoError as error:
            raise OrderRepositoryUnavailableError("Lecture MongoDB impossible") from error
        if document is None:
            return None
        return _to_entity(document)

    def get_all(self) -> list[OrderEntity]:
        return [order for order, _label in self._read_valid(with_label=False)]

    def get_training_data(self) -> tuple[list[OrderEntity], list[int]]:
        """Retourne les commandes étiquetées et leurs labels, dans le même ordre."""
        rows = self._read_valid(with_label=True)
        orders = [order for order, _label in rows]
        labels = [label for _order, label in rows]
        logger.info("Données d'entraînement lues depuis MongoDB (commandes=%d)", len(orders))
        return orders, labels

    def count(self) -> int:
        try:
            return self._collection.count_documents({})
        except PyMongoError as error:
            raise OrderRepositoryUnavailableError("Comptage MongoDB impossible") from error

    def _read_valid(self, with_label: bool) -> list[tuple[OrderEntity, int | None]]:
        """Parcourt la collection et écarte les documents invalides."""
        rows: list[tuple[OrderEntity, int | None]] = []
        rejected = 0
        try:
            for document in self._collection.find({}):
                try:
                    order = _to_entity(document)
                    label = self._label(document, order) if with_label else None
                except InvalidOrderError as error:
                    rejected += 1
                    logger.debug("Document écarté (_id=%s) : %s", document.get("_id"), error)
                    continue
                rows.append((order, label))
        except PyMongoError as error:
            raise OrderRepositoryUnavailableError("Lecture MongoDB impossible") from error

        if rejected:
            logger.warning("%d document(s) invalide(s) écarté(s) de la collection %s",
                           rejected, COLLECTION)
        return rows

    def _label(self, document: dict[str, Any], order: OrderEntity) -> int:
        """Étiquette réelle si le document en porte une, sinon étiquette calculée."""
        if LABEL_FIELD not in document and self._labeler is not None:
            return self._labeler(order)
        return _to_label(document)


def _to_entity(document: dict[str, Any]) -> OrderEntity:
    try:
        validated = _OrderDocument.model_validate(document)
    except ValidationError as error:
        raise InvalidOrderError(str(error)) from error
    return OrderEntity(**validated.model_dump())


def _to_label(document: dict[str, Any]) -> int:
    label = document.get(LABEL_FIELD)
    # bool est un int en Python : True/False sont acceptés au même titre que 1/0
    if label not in (0, 1):
        raise InvalidOrderError(f"{LABEL_FIELD} doit valoir 0 ou 1 (reçu : {label!r})")
    return int(label)


def _to_document(order: OrderEntity) -> dict[str, Any]:
    try:
        return _OrderDocument.model_validate(order, from_attributes=True).model_dump()
    except ValidationError as error:
        raise InvalidOrderError(str(error)) from error
