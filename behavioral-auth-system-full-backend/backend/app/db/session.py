"""
Engine and session management.

SQLite requires a couple of non-default settings for this workload:

- `check_same_thread=False` because the FastAPI app (and its background
  authentication loop) may access the connection pool from multiple threads.
- `PRAGMA foreign_keys=ON` because SQLite disables FK enforcement by default,
  and this schema relies on ON DELETE CASCADE / SET NULL behavior.
- WAL journal mode for better concurrent read/write behavior between the
  live authentication loop and the dashboard's read queries.
"""
from __future__ import annotations

import logging
from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.base import Base
from app.db.models import *  # noqa: F401,F403  (ensures all models register with Base.metadata)

logger = logging.getLogger(__name__)

_settings = get_settings()

engine: Engine = None  # populated by init_engine()
SessionLocal: sessionmaker[Session] = None  # populated by init_engine()


def init_engine() -> Engine:
    """Create (or return the existing) module-level engine and session factory."""
    global engine, SessionLocal

    if engine is not None:
        return engine

    from sqlalchemy import create_engine

    engine = create_engine(
        _settings.database_url,
        echo=_settings.database_echo,
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record) -> None:  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    return engine


def init_db() -> None:
    """Create all tables that don't yet exist. Idempotent."""
    init_engine()
    Base.metadata.create_all(bind=engine)
    logger.info("Database initialized at %s", _settings.database_path)


def get_session_factory() -> sessionmaker[Session]:
    if SessionLocal is None:
        init_engine()
    return SessionLocal


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency: yields a request-scoped Session, closed on exit."""
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    """
    Context manager for non-FastAPI code paths (background workers, scripts,
    tests) that need a transactional session with automatic commit/rollback.
    """
    factory = get_session_factory()
    db = factory()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
