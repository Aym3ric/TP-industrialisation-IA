"""Temps réel : une commande express qui arrive est poussée aux logisticiens."""

import asyncio
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from src.livraison_express_lite.api.app import create_app
from src.livraison_express_lite.api.streaming import sse_stream
from src.livraison_express_lite.core.express_stream import ExpressBroadcaster, ExpressWatcher
from src.livraison_express_lite.core.learning.ml_predict import MLPredict
from src.livraison_express_lite.infrastructure.implementation.dev.in_memory_order_feed import (
    InMemoryOrderFeed,
)

from .conftest import FakeModel


class ThresholdOnDistance:
    """Faux modèle : express si la commande est à moins de 10 km."""

    def predict_proba(self, input_df):
        import numpy as np

        p = 0.9 if float(input_df["distance_km"].iloc[0]) < 10 else 0.1
        return np.array([[1 - p, p]])


def test_le_watcher_ignore_l_historique_puis_notifie_les_seules_commandes_express(order):
    feed = InMemoryOrderFeed()
    feed.push(replace(order, order_id="ANCIENNE", distance_km=1))
    received = []
    watcher = ExpressWatcher(feed, MLPredict(ThresholdOnDistance(), threshold=0.5), received.append)

    assert watcher.poll_once() == []  # premier passage : positionnement, pas d'historique

    feed.push(replace(order, order_id="PROCHE", distance_km=2))
    feed.push(replace(order, order_id="LOINTAINE", distance_km=40))
    events = watcher.poll_once()

    assert [e["order_id"] for e in events] == ["PROCHE"]
    assert received == events
    assert events[0]["source"] == "erp"
    assert watcher.poll_once() == []  # rien de neuf


def test_l_evenement_ne_contient_pas_de_donnees_superflues(order):
    feed = InMemoryOrderFeed()
    watcher = ExpressWatcher(feed, MLPredict(FakeModel(0.9), threshold=0.5), lambda e: None)
    watcher.poll_once()
    feed.push(order)

    (event,) = watcher.poll_once()

    assert "customer_type" not in event and "order_value_eur" not in event


def test_flux_sse_diffuse_puis_desabonne():
    async def scenario():
        broadcaster = ExpressBroadcaster()
        counts = []
        stream = sse_stream(broadcaster, limit=1, keepalive_seconds=0.05, on_change=counts.append)

        assert (await anext(stream)).startswith("retry:")
        assert broadcaster.subscriber_count == 1
        assert await anext(stream) == ": keepalive\n\n"

        broadcaster.publish({"order_id": "CMD-1", "probability": 0.9})
        message = await anext(stream)
        with pytest.raises(StopAsyncIteration):
            await anext(stream)
        return message, broadcaster.subscriber_count, counts

    message, remaining, counts = asyncio.run(scenario())

    assert message.startswith("event: express\nid: CMD-1\ndata: ")
    assert '"probability": 0.9' in message
    assert remaining == 0
    assert counts == [1, 0]


def test_un_client_lent_perd_les_plus_vieux_evenements():
    async def scenario():
        broadcaster = ExpressBroadcaster(max_queue=2)
        queue = broadcaster.subscribe()
        for i in range(3):
            broadcaster.publish({"order_id": i})
        await asyncio.sleep(0)  # laisse la boucle exécuter les dépôts
        return [queue.get_nowait()["order_id"] for _ in range(queue.qsize())]

    assert asyncio.run(scenario()) == [1, 2]


def test_predict_express_publie_un_evenement(order):
    app = create_app()
    app.state.predict_service = MLPredict(FakeModel(0.9), threshold=0.5)
    published = []
    app.state.broadcaster.publish = published.append

    TestClient(app).post("/predict", json=order.__dict__)

    assert published and published[0]["source"] == "api"


def test_page_logisticien_servie():
    response = TestClient(create_app()).get("/logisticien")

    assert response.status_code == 200
    assert "EventSource" in response.text
