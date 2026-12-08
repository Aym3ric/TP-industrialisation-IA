"""Métriques Prometheus de l'API : santé du service ET comportement du modèle.

Exposées sur `GET /metrics`, lues par Prometheus (docker-compose.monitoring.yml) et
affichées dans Grafana. Trois familles :

- **service** : nombre de requêtes, codes de retour et latence par route ;
- **modèle en service** : chargé ou non, version, date d'entraînement et métriques
  de validation (lues dans la model card écrite par le job `train`) ;
- **comportement en production** : décisions oui/non et distribution des
  probabilités. Une dérive de la part d'« express » ou de la distribution signale
  un changement des données d'entrée (data drift) avant même d'avoir les vraies
  étiquettes.

Chaque application a son propre registre : les tests créent plusieurs applications
sans collision de noms de métriques.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    PlatformCollector,
    ProcessCollector,
    generate_latest,
)

from ..domain.entities import ModelEntity, PredictionEntity

# Latences attendues pour une régression logistique : quelques millisecondes.
_LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5)
_PROBABILITY_BUCKETS = tuple(i / 10 for i in range(1, 11))


class ApiMetrics:
    """Regroupe les métriques de l'API et les opérations qui les alimentent."""

    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        # CPU, mémoire, descripteurs de fichiers du processus (Linux) et version Python.
        ProcessCollector(registry=self.registry)
        PlatformCollector(registry=self.registry)

        self.requests = Counter(
            "http_requests_total",
            "Requêtes HTTP traitées, par méthode, route et code de retour.",
            ["method", "route", "status"],
            registry=self.registry,
        )
        self.latency = Histogram(
            "http_request_duration_seconds",
            "Durée de traitement des requêtes HTTP, par route.",
            ["method", "route"],
            buckets=_LATENCY_BUCKETS,
            registry=self.registry,
        )
        self.predictions = Counter(
            "predictions_total",
            "Prédictions servies, par décision (oui / non).",
            ["decision"],
            registry=self.registry,
        )
        self.probability = Histogram(
            "prediction_probability",
            "Distribution des probabilités prédites (suivi de dérive).",
            buckets=_PROBABILITY_BUCKETS,
            registry=self.registry,
        )
        self.model_loaded = Gauge(
            "model_loaded", "1 si un modèle est chargé et prêt à prédire.", registry=self.registry
        )
        self.model_info = Gauge(
            "model_info", "Version du modèle en service (valeur toujours 1).", ["version"],
            registry=self.registry,
        )
        self.model_trained_at = Gauge(
            "model_trained_timestamp_seconds",
            "Date d'entraînement du modèle en service (epoch, secondes).",
            registry=self.registry,
        )
        self.model_metric = Gauge(
            "model_validation_metric",
            "Métriques du modèle sur le jeu de test au moment de l'entraînement.",
            ["metric"],
            registry=self.registry,
        )
        self.express_notifications = Counter(
            "express_notifications_total",
            "Commandes express poussées aux logisticiens (flux temps réel).",
            registry=self.registry,
        )
        self.stream_subscribers = Gauge(
            "express_stream_subscribers",
            "Logisticiens connectés au flux temps réel.",
            registry=self.registry,
        )

    def set_model(self, loaded: bool, card: ModelEntity | None, version: str) -> None:
        """Publie l'état du modèle en service (appelé au démarrage de l'API)."""
        self.model_loaded.set(1 if loaded else 0)
        if not loaded:
            return
        self.model_info.labels(version=card.model_version if card else version).set(1)
        if card is None:
            return
        if card.trained_at is not None:
            self.model_trained_at.set(card.trained_at.timestamp())
        for name, value in card.metrics.items():
            self.model_metric.labels(metric=name).set(value)

    def observe_prediction(self, prediction: PredictionEntity) -> None:
        """Comptabilise une décision et sa probabilité."""
        self.predictions.labels(decision=prediction.decision).inc()
        self.probability.observe(prediction.probability)

    async def middleware(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """Mesure chaque requête. La route est le gabarit (`/predict`), jamais l'URL
        brute : une URL par identifiant ferait exploser le nombre de séries."""
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            path = getattr(route, "path", "inconnue")
            self.latency.labels(request.method, path).observe(time.perf_counter() - started)
            self.requests.labels(request.method, path, str(status)).inc()

    def render(self) -> Response:
        """Réponse `GET /metrics` au format texte de Prometheus."""
        return Response(generate_latest(self.registry), media_type=CONTENT_TYPE_LATEST)
