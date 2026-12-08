"""Temps réel : prévenir les logisticiens dès qu'une commande express arrive.

    MongoDB (ETL / ERP) ──► ExpressWatcher ──► modèle ──► ExpressBroadcaster ──► SSE
                                                 ▲                                 │
    POST /predict (éligible) ────────────────────┘                    page /logisticien

- `ExpressWatcher` lit les nouvelles commandes du flux (`OrderFeed`) toutes les
  quelques secondes, les fait évaluer par le modèle et garde les éligibles.
- `ExpressBroadcaster` diffuse chaque événement à tous les logisticiens connectés.
  Chaque abonné a sa propre file bornée : un client lent perd ses plus vieux
  événements au lieu de faire grossir la mémoire du serveur.

Ce module ne connaît ni FastAPI ni MongoDB : il reçoit des abstractions.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable
from typing import Any

from ..domain.entities import OrderEntity, PredictionEntity
from ..infrastructure.order_feed import OrderFeed
from .learning.ml_predict import MLPredict

logger = logging.getLogger(__name__)

ExpressEvent = dict[str, Any]


def express_event(order: OrderEntity, prediction: PredictionEntity, source: str) -> ExpressEvent:
    """Ce qu'un logisticien a besoin de savoir, et rien de plus (minimisation RGPD)."""
    return {
        "order_id": order.order_id,
        "delivery_zone": order.delivery_zone,
        "distance_km": order.distance_km,
        "weight_kg": order.weight_kg,
        "preparation_time_min": order.preparation_time_min,
        "probability": prediction.probability,
        "model_version": prediction.model_version,
        "prediction_timestamp": prediction.prediction_timestamp,
        "source": source,
    }


class ExpressBroadcaster:
    """Diffusion en mémoire (pub/sub) vers les abonnés connectés à ce processus.

    `publish` peut être appelé depuis n'importe quel thread (les endpoints FastAPI
    synchrones tournent dans un pool de threads) : l'écriture dans chaque file est
    confiée à la boucle asyncio de l'abonné.

    Args:
        max_queue: événements gardés au plus par abonné.
    """

    def __init__(self, max_queue: int = 100) -> None:
        self._max_queue = max_queue
        self._subscribers: dict[asyncio.Queue[ExpressEvent], asyncio.AbstractEventLoop] = {}
        self._lock = threading.Lock()

    @property
    def subscriber_count(self) -> int:
        """Nombre de logisticiens connectés."""
        return len(self._subscribers)

    def subscribe(self) -> asyncio.Queue[ExpressEvent]:
        """Abonne l'appelant (à appeler depuis la boucle asyncio qui lira la file)."""
        queue: asyncio.Queue[ExpressEvent] = asyncio.Queue(maxsize=self._max_queue)
        with self._lock:
            self._subscribers[queue] = asyncio.get_running_loop()
        return queue

    def unsubscribe(self, queue: asyncio.Queue[ExpressEvent]) -> None:
        """Désabonne (déconnexion du client)."""
        with self._lock:
            self._subscribers.pop(queue, None)

    def publish(self, event: ExpressEvent) -> int:
        """Envoie l'événement à tous les abonnés ; retourne leur nombre."""
        with self._lock:
            targets = list(self._subscribers.items())
        for queue, loop in targets:
            try:
                loop.call_soon_threadsafe(self._put, queue, event)
            except RuntimeError:  # boucle fermée : client parti entre-temps
                self.unsubscribe(queue)
        return len(targets)

    @staticmethod
    def _put(queue: asyncio.Queue[ExpressEvent], event: ExpressEvent) -> None:
        if queue.full():
            queue.get_nowait()  # client lent : on sacrifie l'événement le plus ancien
        queue.put_nowait(event)


class ExpressWatcher:
    """Surveille le flux de commandes et publie celles éligibles à l'express.

    Args:
        feed: flux des nouvelles commandes.
        predict_service: modèle en service.
        on_express: appelé pour chaque commande éligible (diffusion, métriques…).
    """

    def __init__(
        self,
        feed: OrderFeed,
        predict_service: MLPredict,
        on_express: Callable[[ExpressEvent], None],
    ) -> None:
        self._feed = feed
        self._predict = predict_service
        self._on_express = on_express
        self._position: str | None = None
        self._started = False

    def poll_once(self) -> list[ExpressEvent]:
        """Lit les nouvelles commandes, prédit, publie les éligibles (appel bloquant).

        Au premier appel, se positionne sur la dernière commande existante : seules
        les commandes arrivées ensuite sont notifiées.
        """
        if not self._started:
            self._position = self._feed.latest_position()
            self._started = True
            return []

        orders, self._position = self._feed.read_after(self._position)
        events = []
        for order in orders:
            prediction = self._predict.predict(order)
            if prediction.express_eligible:
                event = express_event(order, prediction, source="erp")
                self._on_express(event)
                events.append(event)
        if orders:
            logger.debug("Flux : %d commande(s) lue(s), %d express", len(orders), len(events))
        return events

    async def run(self, interval_seconds: float) -> None:
        """Boucle de surveillance (tâche de fond de l'API). Une panne de la base est
        journalisée puis retentée : elle n'arrête ni la boucle ni l'API."""
        logger.info("Surveillance du flux de commandes (toutes les %.1f s)", interval_seconds)
        while True:
            try:
                await asyncio.to_thread(self.poll_once)
            except Exception:  # noqa: BLE001 — la boucle doit survivre à toute erreur
                logger.exception("Lecture du flux de commandes impossible, nouvel essai")
            await asyncio.sleep(interval_seconds)
