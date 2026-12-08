"""API HTTP de livraison express : prédiction, santé et monitoring.

Le modèle est chargé **une fois** au démarrage depuis l'artefact produit par le job
`train` : l'API ne réentraîne jamais.
"""

from __future__ import annotations

import logging
from dataclasses import asdict

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from ..core.core import Core
from ..domain.entities import ModelEntity, OrderEntity, PredictionEntity
from .monitoring import ApiMetrics

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """Créer l'API, charger le modèle persisté s'il existe et brancher le monitoring.

    Une absence de modèle n'empêche pas le démarrage : `/health/ready` et `/predict`
    répondent 503 et la métrique `model_loaded` vaut 0.
    """
    api = FastAPI(
        title="Livraison Express Lite",
        description="Prédiction d'éligibilité d'une commande à la livraison express.",
    )
    metrics = ApiMetrics()
    api.state.metrics = metrics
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
        return prediction

    return api


app = create_app()
