from __future__ import annotations

import os

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


def database_url() -> str:
    """Return the configured application database URL."""

    load_dotenv()
    url = os.getenv("GARMIN_DATABASE_URL")
    if not url:
        raise RuntimeError("GARMIN_DATABASE_URL is not configured")
    return url


def create_db_engine(url: str | None = None, *, echo: bool = False) -> Engine:
    """Create an engine without opening a connection until first use."""

    return create_engine(url or database_url(), echo=echo)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create transaction-scoped sessions for services and request handlers."""

    return sessionmaker(bind=engine, expire_on_commit=False)
