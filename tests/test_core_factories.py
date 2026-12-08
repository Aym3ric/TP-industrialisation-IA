"""Les fabriques de `Core` choisissent l'implémentation d'après la configuration seule."""

import pytest

from src.livraison_express_lite.core.core import Core
from src.livraison_express_lite.infrastructure.implementation.dev.in_memory_order_repository import (
    InMemoryOrderRepository,
)
from src.livraison_express_lite.infrastructure.implementation.file.file_model_repository import (
    FileModelRepository,
)


def test_memory_url_donne_le_depot_en_memoire():
    assert isinstance(Core.build_order_repository("memory://"), InMemoryOrderRepository)


def test_schema_de_commandes_inconnu_est_refuse():
    with pytest.raises(ValueError, match="redis://"):
        Core.build_order_repository("redis://localhost:6379")


@pytest.mark.parametrize("location", ["models/model.joblib", "file://models/model.joblib"])
def test_chemin_ou_file_donne_le_depot_fichier(location):
    assert isinstance(Core.build_model_repository(location), FileModelRepository)


def test_schema_de_modele_inconnu_est_refuse():
    with pytest.raises(ValueError, match="azureblob://"):
        Core.build_model_repository("azureblob://conteneur/model.joblib")


def test_depot_fichier_sans_artefact_renvoie_none(tmp_path):
    assert FileModelRepository(tmp_path / "absent.joblib").load() is None
