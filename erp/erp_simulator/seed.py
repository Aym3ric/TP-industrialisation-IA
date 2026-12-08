"""Jeu de données de l'environnement de test : écrit dans MongoDB seulement.

Contrairement au simulateur, pas de flux continu ni de PostgreSQL : un historique
2023+ déterministe (identifiants, valeurs et dates figés par SEED_TODAY), pour que
chaque exécution des tests parte exactement des mêmes données.
"""

from __future__ import annotations

import logging
import os
from datetime import date

from generator import OrderGenerator
from storage import MongoWriter


def main() -> None:
    logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s [seed] %(message)s")
    count = int(os.getenv("SEED_ORDERS", "1000"))
    today = date.fromisoformat(os.getenv("SEED_TODAY", "2026-01-01"))

    writer = MongoWriter(os.environ["MONGO_URI"])
    try:
        written = writer.write(OrderGenerator().recent_history(count, today))
        logging.info("MongoDB : %d commandes de test écrites (2023 -> %s).", written, today)
    finally:
        writer.close()


if __name__ == "__main__":
    main()
