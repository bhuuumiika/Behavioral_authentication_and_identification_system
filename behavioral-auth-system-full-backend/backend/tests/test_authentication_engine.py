from __future__ import annotations

import datetime as dt

import pytest

from app.db.models.enums import Modality, PolicyAction, RiskLevel
from app.repositories.auth_log_repository import AuthenticationLogRepository
from app.repositories.risk_event_repository import RiskEventRepository
from app.schemas.events import KeyEventType, KeystrokeEvent
from app.services.authentication_engine import AuthenticationEngine
from app.services.enrollment_engine import EnrollmentEngine

pytestmark = pytest.mark.usefixtures("isolated_model_storage")

ELECTRON_SESSION_ID = "auth-electron-session"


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


def _enroll_keystroke_user(db_session, username: str) -> int:
    from app.repositories.user_repository import UserRepository

    user = UserRepository(db_session).create(username=username)
    db_session.commit()

    engine = EnrollmentEngine(db_session)
    engine.start_session(user.id, Modality.KEYSTROKE, target_sample_count=1)
    db_session.commit()

    now = dt.datetime(2026, 1, 1, 12, 0, 0)
    engine.ingest_events(
        user.id, "enroll-session", Modality.KEYSTROKE, _keystroke_events(user.id, now, 20), window_end=now
    )
    db_session.commit()
    return user.id


def test_tick_with_no_active_model_returns_no_signal(db_session):
    from app.repositories.user_repository import UserRepository

    user = UserRepository(db_session).create(username="unenrolled")
    db_session.commit()

    engine = AuthenticationEngine(db_session)
    result = engine.run_tick(
        user.id, ELECTRON_SESSION_ID, events=[], window_end=dt.datetime.now(dt.timezone.utc)
    )
    assert result.has_signal is False


def test_tick_with_enrolled_user_produces_bounded_confidence(db_session):
    user_id = _enroll_keystroke_user(db_session, "auth_subject")
    engine = AuthenticationEngine(db_session)

    now = dt.datetime(2026, 1, 1, 13, 0, 0)
    result = engine.run_tick(
        user_id, ELECTRON_SESSION_ID, _keystroke_events(user_id, now, 20), window_end=now
    )

    assert result.has_signal is True
    assert 0.0 <= result.fused_confidence <= 1.0
    assert result.risk_level in RiskLevel
    assert result.policy_action in {a.value for a in PolicyAction}


def test_tick_persists_authentication_log(db_session):
    user_id = _enroll_keystroke_user(db_session, "log_subject")
    engine = AuthenticationEngine(db_session)

    now = dt.datetime(2026, 1, 1, 13, 0, 0)
    result = engine.run_tick(
        user_id, ELECTRON_SESSION_ID, _keystroke_events(user_id, now, 20), window_end=now
    )
    db_session.commit()

    log_repo = AuthenticationLogRepository(db_session)
    log = log_repo.get(result.authentication_log_id)
    assert log is not None
    assert log.predicted_user_id == user_id
    assert log.modality_scores  # encrypted-JSON round trip works


def test_low_risk_tick_does_not_create_risk_event(db_session):
    user_id = _enroll_keystroke_user(db_session, "quiet_subject")
    engine = AuthenticationEngine(db_session)

    # Force a lenient threshold so typical (matching) behavior reads as LOW risk.
    engine.risk_engine.set_thresholds({"low": 0.01, "medium": 0.02, "high": 0.03})
    db_session.commit()

    now = dt.datetime(2026, 1, 1, 13, 0, 0)
    result = engine.run_tick(
        user_id, ELECTRON_SESSION_ID, _keystroke_events(user_id, now, 20), window_end=now
    )
    db_session.commit()

    assert result.risk_level == RiskLevel.LOW
    assert result.risk_event_id is None


def test_critical_risk_tick_creates_risk_event(db_session):
    user_id = _enroll_keystroke_user(db_session, "impostor_target")
    engine = AuthenticationEngine(db_session)

    # Enrollment used identical, zero-variance spacing (0.2s), so the
    # statistical model's per-feature std floors near-zero. Feeding a
    # drastically different typing rhythm here produces a genuine, large
    # anomaly under the DEFAULT thresholds — no threshold manipulation needed.
    now = dt.datetime(2026, 1, 1, 13, 0, 0)
    impostor_events = _keystroke_events(user_id, now, 20, spacing=0.01)
    result = engine.run_tick(user_id, ELECTRON_SESSION_ID, impostor_events, window_end=now)
    db_session.commit()

    assert result.risk_level == RiskLevel.CRITICAL
    assert result.policy_action == PolicyAction.LOCK.value
    assert result.risk_event_id is not None

    risk_repo = RiskEventRepository(db_session)
    risk_event = risk_repo.get(result.risk_event_id)
    assert risk_event.risk_level == RiskLevel.CRITICAL
    assert risk_event.contributing_modalities  # encrypted-JSON round trip works


def test_feature_vectors_persisted_across_all_window_sizes(db_session):
    from app.repositories.feature_vector_repository import FeatureVectorRepository

    user_id = _enroll_keystroke_user(db_session, "timeline_subject")
    engine = AuthenticationEngine(db_session)

    now = dt.datetime(2026, 1, 1, 13, 0, 0)
    engine.run_tick(user_id, ELECTRON_SESSION_ID, _keystroke_events(user_id, now, 40), window_end=now)
    db_session.commit()

    fv_repo = FeatureVectorRepository(db_session)
    live_vectors = fv_repo.list_for_user(user_id, modality=Modality.KEYSTROKE)
    sizes_seen = {
        v.window_size_seconds for v in live_vectors if v.window_start >= now - dt.timedelta(minutes=1)
    }
    assert len(sizes_seen) > 1  # more than just the canonical window got persisted
