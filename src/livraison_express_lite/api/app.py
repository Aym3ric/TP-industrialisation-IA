"""API HTTP de livraison express : prédiction, temps réel, santé et monitoring.

Le modèle est chargé **une fois** au démarrage depuis l'artefact produit par le job
`train` : l'API ne réentraîne jamais.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse

from ..core.core import Core
from ..core.express_stream import ExpressBroadcaster, ExpressEvent, ExpressWatcher, express_event
from ..domain.entities import ModelEntity, OrderEntity, PredictionEntity
from .monitoring import ApiMetrics
from .streaming import sse_stream

logger = logging.getLogger(__name__)

_LOGISTICIAN_PAGE = Path(__file__).parent / "static" / "logisticien.html"


def create_app() -> FastAPI:
    """Créer l'API, charger le modèle persisté s'il existe et brancher le monitoring.

    Une absence de modèle n'empêche pas le démarrage : `/health/ready` et `/predict`
    répondent 503 et la métrique `model_loaded` vaut 0.
    """
    metrics = ApiMetrics()
    broadcaster = ExpressBroadcaster()

    def notify(event: ExpressEvent) -> None:
        """Diffuse une commande express aux logisticiens et la comptabilise."""
        broadcaster.publish(event)
        metrics.express_notifications.inc()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Démarre la surveillance du flux de commandes, si une source existe."""
        task = None
        core, predict_service = app.state.core, app.state.predict_service
        feed = core.get_order_feed() if core else None
        if feed is not None and predict_service is not None and core.get_settings().stream_enabled:
            watcher = ExpressWatcher(feed, predict_service, notify)
            task = asyncio.create_task(watcher.run(core.get_settings().stream_poll_seconds))
        yield
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    api = FastAPI(
        title="Livraison Express Lite",
        description="Prédiction d'éligibilité d'une commande à la livraison express.",
        lifespan=lifespan,
    )
    api.state.metrics = metrics
    api.state.broadcaster = broadcaster
    api.middleware("http")(metrics.middleware)

    api.state.model_card = None
    try:
        api.state.core = Core(load_model=True)
        api.state.predict_service = api.state.core.get_predict_service()
        if api.state.predict_service is None:
            logger.warning("API démarrée sans modèle chargé")
        else:
            api.state.model_card = api.state.core.get_model_repository().load_model_card()
    except Exception:
        logger.exception("Impossible de charger le modèle au démarrage de l'API")
        api.state.core = None
        api.state.predict_service = None

    version = api.state.core.get_settings().model_version if api.state.core else "inconnue"
    metrics.set_model(api.state.predict_service is not None, api.state.model_card, version)

    @api.get("/health", tags=["santé"])
    def health() -> dict[str, str]:
        """Liveness : le processus répond (n'indique rien sur le modèle)."""
        return {"status": "ok"}

    @api.get("/health/ready", tags=["santé"])
    def health_ready(request: Request):
        """Readiness : 200 si un modèle est chargé, 503 sinon."""
        if request.app.state.predict_service is None:
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "reason": "model_unavailable"},
            )
        return {"status": "ready"}

    @api.get("/metrics", tags=["santé"], include_in_schema=False)
    def prometheus_metrics(request: Request) -> Response:
        """Métriques Prometheus (service + modèle), lues par le scraping."""
        return request.app.state.metrics.render()

    @api.get("/model", response_model=ModelEntity, tags=["modèle"])
    def model_card(request: Request) -> ModelEntity:
        """Model card du modèle en service : version, date, seuil et métriques."""
        card = request.app.state.model_card
        if card is None:
            raise HTTPException(status_code=503, detail="Model card indisponible")
        return card

    @api.post("/predict", response_model=PredictionEntity, tags=["prédiction"])
    def predict(payload: OrderEntity, request: Request) -> PredictionEntity:
        """Prédit l'éligibilité d'une commande à la livraison express.

        Erreurs : 422 si la commande est invalide, 503 si aucun modèle n'est chargé.
        """
        predict_service = request.app.state.predict_service
        if predict_service is None:
            raise HTTPException(status_code=503, detail="Modèle indisponible")

        prediction = predict_service.predict(payload)
        request.app.state.metrics.observe_prediction(prediction)
        logger.debug("Prédiction %s", asdict(prediction))
        if prediction.express_eligible:
            notify(express_event(payload, prediction, source="api"))
        return prediction

    @api.get("/stream/express", tags=["temps réel"])
    async def stream_express(
        request: Request,
        limit: int | None = Query(None, ge=0, description="Arrêter après N événements."),
    ) -> StreamingResponse:
        """Flux Server-Sent Events des commandes éligibles à l'express.

        Un événement `express` par commande, dès son arrivée (base analytique ou
        `POST /predict`). Exemple : `curl -N http://127.0.0.1:8000/stream/express`.
        """
        events = sse_stream(
            request.app.state.broadcaster,
            limit=limit,
            is_disconnected=request.is_disconnected,
            on_change=metrics.stream_subscribers.set,
        )
        return StreamingResponse(
            events,
            media_type="text/event-stream",
            # Pas de mise en tampon par un proxy (nginx) : l'événement part tout de suite.
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @api.get("/logisticien", response_class=HTMLResponse, tags=["temps réel"])
    def logistician_page() -> HTMLResponse:
        """Interface du logisticien : liste en direct + notifications du navigateur."""
        return HTMLResponse(_LOGISTICIAN_PAGE.read_text(encoding="utf-8"))

    return api


app = create_app()
