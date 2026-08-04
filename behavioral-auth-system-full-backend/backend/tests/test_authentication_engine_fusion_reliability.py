from __future__ import annotations

import datetime as dt

import pytest

from app.db.models.enums import Modality
from app.repositories.user_repository import UserRepository
from app.schemas.events import (
    KeyEventType,
    KeystrokeEvent,
    MouseEvent,
    MouseEventType,
)
from app.services.authentication_engine import AuthenticationEngine
from app.services.enrollment_engine import EnrollmentEngine

pytestmark = pytest.mark.usefixtures("isolated_model_storage")

ELECTRON_SESSION_ID = "reliability-electron-session"


def _keystroke_events(user_id: int, window_end: dt.datetime, n: int, spacing: float = 0.2):
    return [
        KeystrokeEvent(
            user_id=user_id,
            session_id=ELECTRON_SESSION_ID,
            timestamp=window_end - dt.timedelta(seconds=(n - i) * spacing),
            event_type=KeyEventType.KEY_DOWN,
            key_category="letter",
        )
        for i in range(n)
    ]


def _mouse_events(user_id: int, window_end: dt.datetime, n: int, spacing: float = 0.15):
    return [
        MouseEvent(
            user_id=user_id,
            session_id=ELECTRON_SESSION_ID,
            timestamp=window_end - dt.timedelta(seconds=(n - i) * spacing),
            event_type=MouseEventType.MOVE,
            x=100 + i,
            y=200 + i,
        )
        for i in range(n)
    ]


def _enroll(db_session, username: str, modality, target: int, n_events: int, event_fn) -> int:
    """Enrolls a user by calling ingest_events() ONCE PER REQUIRED SAMPLE —
    one ingest call produces exactly one canonical-window feature vector
    (one 'sample'), regardless of how many raw events are in it. To reach
    `target` samples and actually complete the session (train + activate a
    model), this has to loop `target` times, each with its own window."""
    user = UserRepository(db_session).create(username=username)
    db_session.commit()

    engine = EnrollmentEngine(db_session)
    engine.start_session(user.id, modality, target_sample_count=target)
    db_session.commit()

    base_time = dt.datetime(2026, 1, 1, 12, 0, 0)
    for i in range(target):
        window_end = base_time + dt.timedelta(seconds=15 * i)
        engine.ingest_events(
            user.id, "enroll-session", modality, event_fn(user.id, window_end, n_events), window_end=window_end
        )
        db_session.commit()
    return user.id


def test_undertrained_solo_modality_yields_no_signal(db_session, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("BBA_MIN_RELIABLE_TRAINING_SAMPLES_FOR_FUSION", "25")
    get_settings.cache_clear()

    # Enrolls with only 1 sample — well below the 25-sample floor set above.
    user_id = _enroll(db_session, "undertrained_solo", Modality.KEYSTROKE, 1, 20, _keystroke_events)

    engine = AuthenticationEngine(db_session)
    tick_time = dt.datetime(2026, 1, 1, 13, 0, 0)
    result = engine.run_tick(
        user_id, ELECTRON_SESSION_ID, _keystroke_events(user_id, tick_time, 20), window_end=tick_time
    )

    assert result.has_signal is False
    get_settings.cache_clear()


def test_reliable_solo_modality_still_produces_a_decision(db_session, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("BBA_MIN_RELIABLE_TRAINING_SAMPLES_FOR_FUSION", "25")
    get_settings.cache_clear()

    # 30 enrollment samples clears the 25-sample floor set above.
    user_id = _enroll(db_session, "reliable_solo", Modality.KEYSTROKE, 30, 20, _keystroke_events)

    engine = AuthenticationEngine(db_session)
    tick_time = dt.datetime(2026, 1, 1, 13, 0, 0)
    result = engine.run_tick(
        user_id, ELECTRON_SESSION_ID, _keystroke_events(user_id, tick_time, 20), window_end=tick_time
    )

    assert result.has_signal is True
    assert result.fused_confidence is not None
    get_settings.cache_clear()


def test_undertrained_modality_excluded_but_reliable_one_still_decides(db_session, monkeypatch):
    """The core scenario this feature exists for: a user has one well-trained
    modality (keystroke) and one undertrained one (mouse, 1 sample — standing
    in for session_context's real-world situation). The undertrained one must
    not be allowed to swing the decision, even though both get scored."""
    from app.core.config import get_settings

    monkeypatch.setenv("BBA_MIN_RELIABLE_TRAINING_SAMPLES_FOR_FUSION", "25")
    get_settings.cache_clear()

    user_id = _enroll(db_session, "mixed_reliability", Modality.KEYSTROKE, 30, 20, _keystroke_events)
    # Same user, second modality, deliberately undertrained (1 sample).
    engine = EnrollmentEngine(db_session)
    engine.start_session(user_id, Modality.MOUSE, target_sample_count=1)
    db_session.commit()
    enroll_time = dt.datetime(2026, 1, 1, 12, 5, 0)
    engine.ingest_events(
        user_id,
        "enroll-session",
        Modality.MOUSE,
        _mouse_events(user_id, enroll_time, 20),
        window_end=enroll_time,
    )
    db_session.commit()

    auth_engine = AuthenticationEngine(db_session)
    tick_time = dt.datetime(2026, 1, 1, 13, 0, 0)
    events = _keystroke_events(user_id, tick_time, 20) + _mouse_events(user_id, tick_time, 20)
    result = auth_engine.run_tick(user_id, ELECTRON_SESSION_ID, events, window_end=tick_time)

    assert result.has_signal is True
    # Both modalities were scored (visible for debugging/retraining)...
    assert Modality.KEYSTROKE in result.modality_scores
    assert Modality.MOUSE in result.modality_scores
    # ...but only keystroke was reliable enough to vote: with mouse excluded,
    # keystroke is the sole fusion participant, so its normalized weight is
    # 1.0 and fused_confidence must exactly equal keystroke's own score.
    assert result.fused_confidence == pytest.approx(result.modality_scores[Modality.KEYSTROKE])
    get_settings.cache_clear()


def test_default_floor_of_one_does_not_exclude_typical_test_enrollment(db_session):
    """Sanity check on the test-suite-wide default (set in conftest's
    isolated_model_storage fixture): the standard 1-sample enrollment
    shortcut used throughout the rest of the test suite must NOT be treated
    as unreliable, or every other test using it would break."""
    user_id = _enroll(db_session, "default_floor_user", Modality.KEYSTROKE, 1, 20, _keystroke_events)

    engine = AuthenticationEngine(db_session)
    tick_time = dt.datetime(2026, 1, 1, 13, 0, 0)
    result = engine.run_tick(
        user_id, ELECTRON_SESSION_ID, _keystroke_events(user_id, tick_time, 20), window_end=tick_time
    )

    assert result.has_signal is True