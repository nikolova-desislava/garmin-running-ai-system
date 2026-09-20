from __future__ import annotations

import os

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


DEFAULT_DATABASE_URL = "postgresql+psycopg://garmin:garmin@localhost:5432/garmin_training"


def database_url() -> str:
    """Return the configured application database URL."""

    return os.getenv("GARMIN_DATABASE_URL", DEFAULT_DATABASE_URL)


def create_db_engine(url: str | None = None, *, echo: bool = False) -> Engine:
    """Create an engine without opening a connection until first use."""

    return create_engine(url or database_url(), echo=echo)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create transaction-scoped sessions for services and request handlers."""

    return sessionmaker(bind=engine, expire_on_commit=False)
