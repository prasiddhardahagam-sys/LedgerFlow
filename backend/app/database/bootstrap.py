from __future__ import annotations

import logging

from sqlalchemy import text

from app.core.config import get_settings
from app.database.connection import SessionLocal
from app.database.seed import seed_database

logger = logging.getLogger(__name__)


def bootstrap_database() -> dict[str, int]:
    settings = get_settings()
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
    finally:
        db.close()

    if not settings.seed_on_startup:
        return {"vendors": 0, "purchase_orders": 0, "items": 0}

    result = seed_database()
    logger.info("Seed complete: %s", result)
    return result


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(bootstrap_database())
