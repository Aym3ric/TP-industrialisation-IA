from datetime import datetime, timezone

from ...config import Settings
from ...domain.entities import OrderEntity, PredictionEntity
from .order_feature import orders_to_dataframe


class MLPredict:
    """Transforme une commande en décision d'éligibilité à la livraison express.

    Args:
        model_pipeline: pipeline scikit-learn entraînée (expose `predict_proba`).
        threshold: seuil de probabilité au-delà duquel la commande est éligible.
            `None` → `MODEL_THRESHOLD` de la configuration.
    """

    def __init__(self, model_pipeline, threshold: float | None = None) -> None:
        settings = Settings()
        self.threshold: float = settings.model_threshold if threshold is None else threshold
        self.model_version: str = settings.model_version
        self.model_pipeline = model_pipeline

    def predict(self, order: OrderEntity) -> PredictionEntity:
        """Prédit l'éligibilité d'une commande.

        Args:
            order: commande à évaluer.

        Returns:
            La probabilité (arrondie à 4 décimales), la décision oui/non, la version
            du modèle et l'horodatage UTC de la prédiction.
        """
        input_df = orders_to_dataframe([order])

        probability = float(self.model_pipeline.predict_proba(input_df)[0, 1])
        eligible = probability >= self.threshold

        return PredictionEntity(
            express_eligible=bool(eligible),
            decision="oui" if eligible else "non",
            probability=round(probability, 4),
            model_version=self.model_version,
            prediction_timestamp=datetime.now(timezone.utc).isoformat(),
        )
