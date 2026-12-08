from dataclasses import asdict, replace

import pytest
from pymongo.errors import ServerSelectionTimeoutError

from src.livraison_express_lite.domain.exceptions import (
    InvalidOrderError,
    OrderRepositoryUnavailableError,
)
from src.livraison_express_lite.infrastructure.implementation.mongo.mongo_order_repository import (
    MongoOrderRepository,
)


class FakeCollection:
    """Double d'une collection pymongo : uniquement les méthodes utilisées par le dépôt."""

    def __init__(self, documents=None):
        self.documents = [dict(doc, _id=i) for i, doc in enumerate(documents or [])]

    def replace_one(self, filter, replacement, upsert=False):
        for i, doc in enumerate(self.documents):
            if doc["order_id"] == filter["order_id"]:
                self.documents[i] = dict(replacement, _id=doc["_id"])
                return
        if upsert:
            self.documents.append(dict(replacement, _id=len(self.documents)))

    def find_one(self, filter):
        return next((d for d in self.documents if d["order_id"] == filter["order_id"]), None)

    def find(self, filter):
        return iter(self.documents)

    def count_documents(self, filter):
        return len(self.documents)


class DownCollection:
    """Collection dont le serveur est injoignable."""

    def __getattr__(self, name):
        def fail(*args, **kwargs):
            raise ServerSelectionTimeoutError("localhost:27017")

        return fail


def document(order, **overrides):
    return {**asdict(order), "express_eligible": 1, **overrides}


def test_save_puis_get_sans_doublon(order):
    repository = MongoOrderRepository(FakeCollection())

    repository.save(order)
    repository.save(order)

    assert repository.count() == 1
    assert repository.get(order.order_id) == order


def test_get_renvoie_none_pour_un_identifiant_inconnu():
    assert MongoOrderRepository(FakeCollection()).get("CMD-INCONNUE") is None


def test_save_refuse_une_commande_sans_identifiant(order):
    with pytest.raises(InvalidOrderError):
        MongoOrderRepository(FakeCollection()).save(replace(order, order_id=None))


def test_les_documents_invalides_sont_ecartes(order):
    collection = FakeCollection(
        [
            document(order),
            document(order, order_id="CMD-2", hour=42),
            document(order, order_id="CMD-3", weather=None),
            {"order_id": "CMD-4"},
        ]
    )

    orders = MongoOrderRepository(collection).get_all()

    assert [o.order_id for o in orders] == [order.order_id]


def test_donnees_entrainement_ecarte_les_labels_invalides(order):
    collection = FakeCollection(
        [
            document(order, express_eligible=0),
            document(order, order_id="CMD-2", express_eligible=1),
            document(order, order_id="CMD-3", express_eligible=None),
            document(order, order_id="CMD-4", express_eligible="oui"),
        ]
    )

    orders, labels = MongoOrderRepository(collection).get_training_data()

    assert [o.order_id for o in orders] == [order.order_id, "CMD-2"]
    assert labels == [0, 1]


def test_les_erreurs_pymongo_deviennent_des_erreurs_du_domaine(order):
    repository = MongoOrderRepository(DownCollection())

    with pytest.raises(OrderRepositoryUnavailableError):
        repository.get_all()
    with pytest.raises(OrderRepositoryUnavailableError):
        repository.save(order)


def test_le_labeler_etiquette_les_documents_sans_label(order):
    sans_label = {k: v for k, v in document(order).items() if k != "express_eligible"}
    collection = FakeCollection([sans_label, document(order, order_id="CMD-2", express_eligible=0)])

    _orders, labels = MongoOrderRepository(collection, labeler=lambda _o: 1).get_training_data()

    # l'étiquette réelle reste prioritaire sur l'étiquette calculée
    assert labels == [1, 0]
