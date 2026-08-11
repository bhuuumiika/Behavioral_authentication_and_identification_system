from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models import *  # noqa: F401,F403 register all models on Base.metadata


@pytest.fixture()
def db_session():
    """
    A fresh, isolated in-memory SQLite database per test.

    StaticPool + check_same_thread=False lets a single in-memory connection
    be shared safely within one test's session lifecycle.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _fk_pragma(dbapi_connection, _):  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, future=True)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


@pytest.fixture()
def isolated_model_storage(tmp_path, monkeypatch):
    """Point model storage at a per-test temp dir and clear the settings/model caches.

    Not autouse (only tests that actually train/score models need it) — request
    it explicitly in tests that call ModelManager, EnrollmentEngine, etc.
    """
    from app.core.config import get_settings
    from app.ml.model_manager import _MODEL_CACHE

    monkeypatch.setenv("BBA_MODEL_STORAGE_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("BBA_MIN_RELIABLE_TRAINING_SAMPLES_FOR_FUSION", "1")
    get_settings.cache_clear()
    _MODEL_CACHE.clear()
    yield
    get_settings.cache_clear()
    _MODEL_CACHE.clear()


@pytest.fixture()
def client(db_session, tmp_path, monkeypatch):
    """
    A FastAPI TestClient with `get_db` overridden to the isolated in-memory
    `db_session` and API-key auth bypassed. The startup event's `init_db()`
    still touches a *real* SQLite path, so that's isolated to tmp_path too.
    """
    from fastapi.testclient import TestClient

    from app.api.deps import get_db, require_internal_api_key
    from app.api.main import create_app
    from app.core.config import get_settings
    from app.ml.model_manager import _MODEL_CACHE

    monkeypatch.setenv("BBA_DATABASE_DIR", str(tmp_path / "db"))
    monkeypatch.setenv("BBA_MODEL_STORAGE_DIR", str(tmp_path / "models"))
    # Same reasoning as isolated_model_storage's identical line: most tests
    # (this file included) enroll with the standard 1-sample shortcut for
    # speed, which is well below the real 25-sample fusion-reliability
    # floor. Without this override, AuthenticationEngine correctly (by
    # design) excludes that undertrained model from fusion, so has_signal
    # comes back False for tests that never intended to exercise that
    # feature at all.
    monkeypatch.setenv("BBA_MIN_RELIABLE_TRAINING_SAMPLES_FOR_FUSION", "1")
    get_settings.cache_clear()
    _MODEL_CACHE.clear()

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[require_internal_api_key] = lambda: None
    with TestClient(app) as test_client:
        yield test_client

    get_settings.cache_clear()
    _MODEL_CACHE.clear()
