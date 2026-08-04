from __future__ import annotations

import datetime as dt

import pytest

from app.db.models.enums import EnrollmentStatus, Modality, UserStatus
from app.repositories.user_repository import UserRepository
from app.schemas.events import KeyEventType, KeystrokeEvent
from app.services.enrollment_engine import DEFAULT_ENROLLMENT_TARGETS, EnrollmentEngine

pytestmark = pytest.mark.usefixtures("isolated_model_storage")

USER_SESSION_ID = "electron-session-1"


def _make_user(db_session):
    return UserRepository(db_session).create(username="enrollee")


def _keystroke_batch(user_id: int, window_end: dt.datetime, n: int, spacing: float = 0.2):
    """A batch of n key_down events spaced `spacing` seconds apart, ending near window_end."""
    events = []
    for i in range(n):
        t = window_end - dt.timedelta(seconds=(n - i) * spacing)
        events.append(
            KeystrokeEvent(
                user_id=user_id, session_id=USER_SESSION_ID, timestamp=t,
                event_type=KeyEventType.KEY_DOWN, key_category="letter",
            )
        )
    return events


def test_start_session_is_idempotent(db_session):
    user = _make_user(db_session)
    db_session.commit()
    engine = EnrollmentEngine(db_session)

    first = engine.start_session(user.id, Modality.KEYSTROKE)
    db_session.commit()
    second = engine.start_session(user.id, Modality.KEYSTROKE)

    assert first.id == second.id


def test_start_session_uses_default_target_when_unspecified(db_session):
    user = _make_user(db_session)
    db_session.commit()
    engine = EnrollmentEngine(db_session)

    session = engine.start_session(user.id, Modality.MOUSE)
    assert session.target_sample_count == DEFAULT_ENROLLMENT_TARGETS[Modality.MOUSE]


def test_ingest_events_without_active_session_raises(db_session):
    user = _make_user(db_session)
    db_session.commit()
    engine = EnrollmentEngine(db_session)

    with pytest.raises(LookupError):
        engine.ingest_events(
            user.id, USER_SESSION_ID, Modality.KEYSTROKE,
            events=[], window_end=dt.datetime.now(dt.timezone.utc),
        )


def test_ingest_events_persists_feature_vectors_and_advances_sample_count(db_session):
    user = _make_user(db_session)
    db_session.commit()
    engine = EnrollmentEngine(db_session)
    engine.start_session(user.id, Modality.KEYSTROKE, target_sample_count=1000)
    db_session.commit()

    now = dt.datetime(2026, 1, 1, 12, 0, 0)
    events = _keystroke_batch(user.id, now, n=20)

    result = engine.ingest_events(user.id, USER_SESSION_ID, Modality.KEYSTROKE, events, window_end=now)
    db_session.commit()

    assert result.vectors_persisted > 0
    assert result.sample_count > 0
    assert result.session_completed is False


def test_completing_target_samples_trains_and_activates_model(db_session):
    user = _make_user(db_session)
    db_session.commit()
    engine = EnrollmentEngine(db_session)
    # Small target so a single canonical-window vector completes it.
    engine.start_session(user.id, Modality.KEYSTROKE, target_sample_count=1)
    db_session.commit()

    now = dt.datetime(2026, 1, 1, 12, 0, 0)
    events = _keystroke_batch(user.id, now, n=20)

    result = engine.ingest_events(user.id, USER_SESSION_ID, Modality.KEYSTROKE, events, window_end=now)
    db_session.commit()

    assert result.session_completed is True
    assert result.training_metrics is not None
    assert result.training_metrics["algorithm"] in ("statistical_profile", "isolation_forest")


def test_abandon_session_marks_insufficient(db_session):
    user = _make_user(db_session)
    db_session.commit()
    engine = EnrollmentEngine(db_session)
    session = engine.start_session(user.id, Modality.GUI_INTERACTION, target_sample_count=1000)
    db_session.commit()

    updated = engine.abandon_session(session.id)
    assert updated.status == EnrollmentStatus.INSUFFICIENT_DATA


def test_get_status_reports_all_modalities(db_session):
    user = _make_user(db_session)
    db_session.commit()
    engine = EnrollmentEngine(db_session)

    status = engine.get_status(user.id)
    assert set(status.keys()) == set(Modality)
    assert all("target_sample_count" in v for v in status.values())


def test_user_activated_only_after_all_required_modalities_complete(db_session):
    user = _make_user(db_session)
    db_session.commit()
    engine = EnrollmentEngine(db_session)
    now = dt.datetime(2026, 1, 1, 12, 0, 0)

    # Complete keystroke enrollment only.
    engine.start_session(user.id, Modality.KEYSTROKE, target_sample_count=1)
    db_session.commit()
    result = engine.ingest_events(
        user.id, USER_SESSION_ID, Modality.KEYSTROKE,
        _keystroke_batch(user.id, now, n=20), window_end=now,
    )
    db_session.commit()

    assert result.session_completed is True
    assert result.user_activated is False  # mouse + gui_interaction still pending

    refreshed_user = UserRepository(db_session).get(user.id)
    assert refreshed_user.status != UserStatus.ACTIVE
