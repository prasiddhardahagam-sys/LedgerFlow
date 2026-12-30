from __future__ import annotations

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.database.connection import get_db


def get_api_settings() -> Settings:
    return get_settings()


def session_factory_for(session: Session) -> sessionmaker:
    return sessionmaker(
        bind=session.get_bind(),
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )


__all__ = ["get_api_settings", "get_db", "session_factory_for"]
