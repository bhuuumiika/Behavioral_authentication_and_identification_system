from __future__ import annotations

import datetime as dt

import pytest

from app.db.models.enums import Modality, PolicyAction
from app.platform.windows_control import ControlActionResult
from app.repositories.user_repository import UserRepository
from app.schemas.events import KeyEventType, KeystrokeEvent
from app.services.authentication_engine import AuthenticationEngine
from app.services.enrollment_engine import EnrollmentEngine
from app.services.notification_service import NotificationEvent, NotificationService

pytestmark = pytest.mark.usefixtures("isolated_model_storage")

ELECTRON_SESSION_ID = "enforce-session"


class FakeWindowsControl:
    def __init__(self):
        self.lock_calls = 0

    def lock_workstation(self):
        self.lock_calls += 1
        return ControlActionResult(success=True, simulated=False, detail="locked (fake)")


class RecordingNotificationService(NotificationService):
    def __init__(self):
        super().__init__(observers=[])
        self.published: list[NotificationEvent] = []

    def publish(self, event: NotificationEvent) -> None:
        self.published.append(event)


def _keystroke_events(user_id: int, window_end: dt.datetime, n: int, spacing: float):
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
    user = UserRepository(db_session).create(username=username)
    db_session.commit()

    engine = EnrollmentEngine(db_session)
    engine.start_session(user.id, Modality.KEYSTROKE, target_sample_count=1)
    db_session.commit()

    now = dt.datetime(2026, 1, 1, 12, 0, 0)
    engine.ingest_events(
        user.id, "enroll-session", Modality.KEYSTROKE, _keystroke_events(user.id, now, 20, 0.2), window_end=now
    )
    db_session.commit()
    return user.id


def test_low_risk_does_not_publish_or_lock(db_session):
    user_id = _enroll_keystroke_user(db_session, "low_risk_subject")
    fake_windows = FakeWindowsControl()
    fake_notify = RecordingNotificationService()
    engine = AuthenticationEngine(db_session, windows_control=fake_windows, notification_service=fake_notify)

    now = dt.datetime(2026, 1, 1, 13, 0, 0)
    result = engine.run_tick(
        user_id, ELECTRON_SESSION_ID, _keystroke_events(user_id, now, 20, 0.2), window_end=now
    )
    db_session.commit()

    assert result.policy_action == PolicyAction.ALLOW.value
    assert fake_notify.published == []
    assert fake_windows.lock_calls == 0


def test_critical_risk_publishes_and_locks(db_session):
    user_id = _enroll_keystroke_user(db_session, "critical_risk_subject")
    fake_windows = FakeWindowsControl()
    fake_notify = RecordingNotificationService()
    engine = AuthenticationEngine(db_session, windows_control=fake_windows, notification_service=fake_notify)

    now = dt.datetime(2026, 1, 1, 13, 0, 0)
    # Mismatched rhythm vs. the enrolled (zero-variance) profile -> CRITICAL.
    impostor_events = _keystroke_events(user_id, now, 20, spacing=0.01)
    result = engine.run_tick(user_id, ELECTRON_SESSION_ID, impostor_events, window_end=now)
    db_session.commit()

    assert result.policy_action == PolicyAction.LOCK.value
    assert len(fake_notify.published) == 1
    assert fake_notify.published[0].level == "critical"
    assert fake_windows.lock_calls == 1
    assert result.enforcement_result is not None
    assert result.enforcement_result.success is True


def test_warn_policy_publishes_warning_notification(db_session):
    user_id = _enroll_keystroke_user(db_session, "warn_subject")
    fake_windows = FakeWindowsControl()
    fake_notify = RecordingNotificationService()
    engine = AuthenticationEngine(db_session, windows_control=fake_windows, notification_service=fake_notify)

    # Force MEDIUM risk regardless of actual confidence, to isolate the
    # enforcement-dispatch logic from the scoring/fusion math.
    engine.risk_engine.set_thresholds({"low": 0.0, "medium": 1e-6, "high": 1.01})
    db_session.commit()

    now = dt.datetime(2026, 1, 1, 13, 0, 0)
    result = engine.run_tick(
        user_id, ELECTRON_SESSION_ID, _keystroke_events(user_id, now, 20, 0.2), window_end=now
    )
    db_session.commit()

    assert result.policy_action == PolicyAction.WARN.value
    assert len(fake_notify.published) == 1
    assert fake_notify.published[0].level == "warning"
    assert fake_windows.lock_calls == 0


def test_step_up_policy_publishes_step_up_notification_without_locking(db_session):
    user_id = _enroll_keystroke_user(db_session, "stepup_subject")
    fake_windows = FakeWindowsControl()
    fake_notify = RecordingNotificationService()
    engine = AuthenticationEngine(db_session, windows_control=fake_windows, notification_service=fake_notify)

    now = dt.datetime(2026, 1, 1, 13, 0, 0)
    # Matching behavior gives a deterministic confidence of ~1.0 against this
    # zero-variance enrolled profile; engineer thresholds so that 1.0 lands
    # reliably in the HIGH bucket rather than depending on exact model output.
    events = _keystroke_events(user_id, now, 20, spacing=0.2)
    engine.risk_engine.set_thresholds({"low": 0.5, "medium": 1.5, "high": 2.0})
    db_session.commit()

    result = engine.run_tick(user_id, ELECTRON_SESSION_ID, events, window_end=now)
    db_session.commit()

    assert result.policy_action == PolicyAction.STEP_UP.value
    assert len(fake_notify.published) == 1
    assert fake_notify.published[0].level == "step_up"
    assert fake_windows.lock_calls == 0


def test_default_windows_control_and_notification_service_used_when_not_injected(db_session):
    """Constructing without explicit collaborators should still work end-to-end (using real defaults)."""
    user_id = _enroll_keystroke_user(db_session, "default_collaborators_subject")
    engine = AuthenticationEngine(db_session)

    now = dt.datetime(2026, 1, 1, 13, 0, 0)
    result = engine.run_tick(
        user_id, ELECTRON_SESSION_ID, _keystroke_events(user_id, now, 20, 0.2), window_end=now
    )
    assert result.has_signal is True
