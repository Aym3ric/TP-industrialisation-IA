"""La model card écrite à l'entraînement est relue par l'API pour le monitoring."""

from datetime import datetime, timezone

from src.livraison_express_lite.api.monitoring import ApiMetrics
from src.livraison_express_lite.domain.entities import ModelEntity
from src.livraison_express_lite.infrastructure.implementation.file.file_model_repository import (
    FileModelRepository,
)


def _card() -> ModelEntity:
    return ModelEntity(
        project="livraison-express-lite",
        model_version="1.2.0",
        model_type="LogisticRegression",
        task="classification binaire",
        target="express_eligible",
        threshold=0.5,
        features=["distance_km"],
        metrics={"roc_auc": 0.91},
        trained_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
    )


def test_model_card_relue_par_un_nouveau_depot(tmp_path):
    path = tmp_path / "model.joblib"
    FileModelRepository(path).save({"un": "modèle"}, _card())

    card = FileModelRepository(path).load_model_card()

    assert card == _card()


def test_metriques_du_modele_exposees():
    metrics = ApiMetrics()
    metrics.set_model(True, _card(), "1.0.0")

    body = metrics.render().body.decode()

    assert 'model_validation_metric{metric="roc_auc"} 0.91' in body
    assert 'model_info{version="1.2.0"} 1.0' in body
    assert "model_loaded 1.0" in body
