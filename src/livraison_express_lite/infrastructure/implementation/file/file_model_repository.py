"""`ModelRepository` sur système de fichiers : un `.joblib` et sa model card, chargés une fois.

Implémentation de l'abstraction `ModelRepository`.

Le notebook (cellule 41) écrit `express_delivery_model.joblib` dans `artifacts/`.
Cet adaptateur charge ce fichier et le garde en mémoire. C'est exactement ce que fait
un service de production au démarrage, et la cellule 43 du notebook (`joblib.load`)
en montre le code.

Ce fichier illustre deux décisions importantes :

- le modèle est chargé **une fois** au démarrage, pas à chaque requête
- l'absence de modèle n'est pas fatale : elle est signalée, et l'API répond 503 sur les
  prédictions tant qu'il n'y a rien à prédire.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import joblib

from ....domain.entities import ModelEntity
from ...model_repository import ModelRepository

logger = logging.getLogger(__name__)


class FileModelRepository(ModelRepository):
    """Enregistre et recharge les artefacts du modèle sur le système de fichiers.

    Args:
        model_path: chemin du fichier `.joblib`. `metrics.json` et `features.json`
            sont écrits dans le même dossier.
    """

    def __init__(self, model_path: str | Path):
        self._model_path = Path(model_path)
        self._model: object | None = None
        self._model_card: ModelEntity | None = None

    def save(self, model: object, model_card: ModelEntity) -> None:
        """Enregistre les artifacts du modèle dans le système de fichiers local."""
        self._model_path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(model, self._model_path)
        (self._model_path.parent / "metrics.json").write_text(
            json.dumps(model_card.metrics, indent=2, sort_keys=True)
        )
        (self._model_path.parent / "features.json").write_text(
            json.dumps(model_card.features, indent=2)
        )
        self._model = model
        self._model_card = model_card

    def load(self, version: str = "") -> object | None:
        """Charge le modèle depuis `model_path`.

        Args:
            version: ignorée, un seul modèle est stocké par chemin (ADR-0002).

        Returns:
            La pipeline scikit-learn, ou `None` si l'artefact n'existe pas encore.
        """
        if not self._model_path.exists():
            return None
        model = joblib.load(self._model_path)
        self._model = model
        logger.info("Modèle chargé depuis %s", self._model_path)
        return model
