"""Racine de composition : le seul endroit qui connaît les classes concrètes.

Ce module assemble les couches :

```text
abstractions/OrderStore            ← implémenté par → infrastructure/…
abstractions/ModelRepository       ← implémenté par → infrastructure/…
      ↓                                        ↓
application/PredictEligibility  ← reçoit des abstractions, pas des classes
      ↓
api/routers/predictions      ← reçoit les cas d'usage via Depends
```

Conséquence : `api/` n'importent **jamais** la couche des implémentations.
Changer de base de données, c'est modifier ce fichier, et un seul test.
Principe SOLID.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from ..config import Settings
from ..domain.entities import ModelEntity
from ..domain.labeling import simulated_express_label
from ..infrastructure.implementation.dev.in_memory_order_repository import InMemoryOrderRepository
from ..infrastructure.implementation.file.file_model_repository import FileModelRepository
from ..infrastructure.implementation.mongo.mongo_order_feed import MongoOrderFeed
from ..infrastructure.implementation.mongo.mongo_order_repository import MongoOrderRepository
from ..infrastructure.model_repository import ModelRepository
from ..infrastructure.order_feed import OrderFeed
from ..infrastructure.order_repository import OrderRepository
from .learning.ml_pipeline import MLPipeline
from .learning.ml_predict import MLPredict

if TYPE_CHECKING:
    # MLflow (importé par ml_trainer) n'est installé que dans l'image `train` :
    # l'API ne doit pas en dépendre (requirements.txt vs requirements-train.txt).
    from .learning.ml_trainer import MLTrainer

logger = logging.getLogger(__name__)


class Core:
    """Assemblage des objets de l'application.

    Une dataclass simple : l'ensemble d'objets devient explicite, lisible en un
    écran, et les tests peuvent en construire un différent de la production.
    """

    _instance = None
    _settings: Settings

    order_repository: OrderRepository
    order_feed: OrderFeed | None
    model_repository: ModelRepository
    model_trainer: MLTrainer
    model_pipeline: MLPipeline
    predict_service: MLPredict

    # Singleton
    def __new__(cls, load_model: bool = False):
        if cls._instance is None:
            cls._instance = super(Core, cls).__new__(cls)
            cls._settings = Settings()
        return cls._instance

    # Constructeur
    def __init__(self, load_model: bool = False):
        """Initialise la classe.

        Les implémentations concrètes sont choisies par les fabriques
        `build_order_repository` et `build_model_repository` à partir de la
        configuration : passer de dev à test ou prod ne demande que des variables
        d'environnement (`ORDER_REPOSITORY_URL`, `MODEL_PATH`), jamais de code.

        Args:
            load_model: `True` pour servir (charge l'artefact existant, sans
                entraîner), `False` pour entraîner (pipeline neuve).
        """
        if getattr(self, "_initialized", False) and self._load_model == load_model:
            return

        self.configure_logging(self._settings)
        logger.info("Initialisation du contexte d'exécution")

        self.order_repository = self.build_order_repository(self._settings.order_repository_url)
        self.order_feed = self.build_order_feed(self._settings.order_repository_url)
        self.model_repository = self.build_model_repository(self._settings.model_path)
        if load_model:
            self.model_pipeline = self.model_repository.load(self._settings.model_version)
            if self.model_pipeline is None:
                logger.warning("Aucun modèle disponible pour la prédiction")
            self.model_trainer = None
            self.predict_service = (
                MLPredict(self.model_pipeline) if self.model_pipeline is not None else None
            )
        else:
            from .learning.ml_trainer import MLTrainer  # import paresseux : voir en-tête

            self.model_pipeline = MLPipeline().get_model_pipeline()
            self.model_trainer = MLTrainer(self.model_pipeline)
            self.predict_service = MLPredict(self.model_pipeline)
        self._load_model = load_model
        self._initialized = True
        logger.info(
            "Contexte initialisé (load_model=%s, model_path=%s, random_seed=%s)",
            load_model,
            self._settings.model_path,
            self._settings.random_seed,
        )

    @staticmethod
    def build_order_repository(url: str) -> OrderRepository:
        """Choisit l'implémentation d'après le schéma de l'URL (ADR-0006).

        `mongodb://...` → base analytique MongoDB, `memory://` → données générées.
        """
        if url.startswith(("mongodb://", "mongodb+srv://")):
            # L'ERP ne fournit pas l'étiquette : règle métier simulée (ADR-0006)
            return MongoOrderRepository.from_url(url, labeler=simulated_express_label)
        if not url or url.startswith("memory://"):
            return InMemoryOrderRepository(generated=True)
        raise ValueError(f"ORDER_REPOSITORY_URL non supportée : {url.split('://')[0]}://")

    @staticmethod
    def build_order_feed(url: str) -> OrderFeed | None:
        """Flux des nouvelles commandes pour le temps réel, s'il existe.

        `mongodb://...` → lecture incrémentale de la base analytique. `memory://` →
        aucun flux externe : seules les prédictions de `POST /predict` sont diffusées.
        """
        if url.startswith(("mongodb://", "mongodb+srv://")):
            return MongoOrderFeed.from_url(url)
        return None

    @staticmethod
    def build_model_repository(location: str) -> ModelRepository:
        """Choisit le stockage des artefacts d'après `MODEL_PATH` (ADR-0002).

        Un chemin (ou `file://chemin`) → système de fichiers / volume monté. Un autre
        schéma (ex. `azureblob://`) lève une erreur explicite tant qu'il n'est pas
        implémenté, plutôt que d'écrire dans un dossier au nom étrange.
        """
        if location.startswith("file://"):
            return FileModelRepository(location.removeprefix("file://"))
        if "://" in location:
            raise ValueError(f"MODEL_PATH non supporté : {location.split('://')[0]}://")
        return FileModelRepository(location)

    def get_settings(self) -> Settings:
        """Configuration chargée depuis l'environnement."""
        return self._settings

    def get_order_repository(self) -> OrderRepository:
        """Dépôt des commandes retenu par la configuration."""
        return self.order_repository

    def get_order_feed(self) -> OrderFeed | None:
        """Flux des nouvelles commandes, ou `None` sans source temps réel."""
        return self.order_feed

    def get_model_repository(self) -> ModelRepository:
        """Dépôt des artefacts du modèle."""
        return self.model_repository

    def get_model_trainer(self) -> MLTrainer | None:
        """Entraîneur, ou `None` en mode service."""
        return self.model_trainer

    def get_model_pipeline(self) -> MLPipeline:
        """Pipeline neuve (entraînement) ou chargée (service)."""
        return self.model_pipeline

    def get_predict_service(self) -> MLPredict | None:
        """Service de prédiction, ou `None` sans modèle."""
        return self.predict_service

    def train_model(self) -> tuple[str, dict[str, float], object, object]:
        """Entraîne le modèle sur les commandes du dépôt puis persiste l'artefact.

        Returns:
            `(run_id MLflow, métriques, prédictions du jeu de test, probabilités)`.
        """
        logger.info("Récupération des données d'entraînement")
        orders, labels = self.order_repository.get_training_data()
        logger.info("Données prêtes (commandes=%d, labels=%d)", len(orders), len(labels))
        run_id, metrics, y_pred, y_proba = self.model_trainer.train(orders, labels)

        model_card = ModelEntity(
            project="livraison-express-lite",
            model_version=self._settings.model_version,
            model_type="LogisticRegression",
            task="classification binaire",
            target="express_eligible",
            threshold=self._settings.model_threshold,
            features=[
                "hour",
                "day_of_week",
                "weekend",
                "distance_km",
                "order_value_eur",
                "weight_kg",
                "stock_available",
                "preparation_time_min",
                "carrier_capacity",
                "weather",
                "delivery_zone",
                "customer_type",
            ],
            metrics=metrics,
            trained_at=datetime.now(timezone.utc),
        )
        self.model_repository.save(self.model_pipeline, model_card)
        logger.info(
            "Modèle sauvegardé au format joblib (path=%s, run_id=%s)",
            self._settings.model_path,
            run_id,
        )
        return run_id, metrics, y_pred, y_proba

    def configure_logging(self, settings: Settings) -> None:
        """On applique le LOG_LEVEL une seule fois."""
        logging.basicConfig(
            level=settings.log_level,
            format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

        logger.debug("Logging configuré avec le niveau %s", settings.log_level)
