from __future__ import annotations

import datetime as dt

import pytest

from app.db.models.enums import FeatureVectorSource, Modality, PolicyAction, RiskLevel
from app.repositories.auth_log_repository import AuthenticationLogRepository
from app.repositories.feature_vector_repository import FeatureVectorRepository
from app.repositories.model_repository import ModelRepository
from app.repositories.user_repository import UserRepository
from app.schemas.events import KeyEventType, KeystrokeEvent
from app.services.enrollment_engine import EnrollmentEngine
from app.services.retraining_service import RetrainingService

pytestmark = pytest.mark.usefixtures("isolated_model_storage")

ELECTRON_SESSION_ID = "retrain-electron-session"


@pytest.fixture(autouse=True)
def fast_retrain_thresholds(monkeypatch):
    """Small thresholds so tests don't need 100 real samples / 24 real hours."""
    from app.core.config import get_settings

    monkeypatch.setenv("BBA_RETRAIN_MIN_NEW_LIVE_SAMPLES", "3")
    monkeypatch.setenv("BBA_RETRAIN_MIN_INTERVAL_HOURS", "1")
    monkeypatch.setenv("BBA_RETRAIN_MIN_MODALITY_CONFIDENCE", "0.6")
    monkeypatch.setenv("BBA_RETRAIN_LOOKBACK_DAYS", "30")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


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


def _enroll_and_activate(db_session, username: str) -> int:
    """Enrolls a user on KEYSTROKE with a single sample, activating a model."""
    user = UserRepository(db_session).create(username=username)
    db_session.commit()

    engine = EnrollmentEngine(db_session)
    engine.start_session(user.id, Modality.KEYSTROKE, target_sample_count=1)
    db_session.commit()

    enroll_time = dt.datetime(2026, 1, 1, 12, 0, 0, tzinfo=dt.timezone.utc)
    engine.ingest_events(
        user.id,
        ELECTRON_SESSION_ID,
        Modality.KEYSTROKE,
        _keystroke_events(user.id, enroll_time, 20),
        window_end=enroll_time,
    )
    db_session.commit()
    return user.id


def _backdate_active_model(db_session, user_id: int, hours_ago: float) -> dt.datetime:
    model = ModelRepository(db_session).get_active(user_id, Modality.KEYSTROKE)
    new_time = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours_ago)
    ModelRepository(db_session).update(model.id, trained_at=new_time)
    db_session.commit()
    return new_time


def _add_live_vector_with_log(
    db_session, user_id: int, window_end: dt.datetime, modality_score: float | None
) -> None:
    """One canonical-window LIVE vector, optionally with a matching AuthenticationLog
    (matched by exact window_end == log.timestamp, same as production code)."""
    FeatureVectorRepository(db_session).create(
        user_id=user_id,
        modality=Modality.KEYSTROKE,
        window_start=window_end - dt.timedelta(seconds=15),
        window_end=window_end,
        window_size_seconds=15,
        features={},
        source=FeatureVectorSource.LIVE,
    )
    if modality_score is not None:
        AuthenticationLogRepository(db_session).create(
            timestamp=window_end,
            predicted_user_id=user_id,
            actual_user_id=None,
            confidence=modality_score,
            modality_scores={Modality.KEYSTROKE.value: modality_score},
            risk_level=RiskLevel.LOW,
            policy_action=PolicyAction.ALLOW,
            reason="test fixture",
        )
    db_session.commit()


def test_no_active_model_does_not_retrain(db_session):
    user = UserRepository(db_session).create(username="unenrolled")
    db_session.commit()

    decision = RetrainingService(db_session).maybe_retrain(user.id, Modality.KEYSTROKE)
    assert decision.retrained is False
    assert decision.reason == "no_active_model"


def test_interval_not_elapsed_skips_immediately_after_training(db_session):
    user_id = _enroll_and_activate(db_session, "fresh_model")

    decision = RetrainingService(db_session).maybe_retrain(user_id, Modality.KEYSTROKE)
    assert decision.retrained is False
    assert decision.reason == "interval_not_elapsed"


def test_not_enough_new_samples_skips(db_session):
    user_id = _enroll_and_activate(db_session, "few_samples")
    trained_at = _backdate_active_model(db_session, user_id, hours_ago=2)

    # Below the threshold of 3.
    for i in range(2):
        _add_live_vector_with_log(
            db_session, user_id, trained_at + dt.timedelta(seconds=15 * (i + 1)), modality_score=0.9
        )

    decision = RetrainingService(db_session).maybe_retrain(user_id, Modality.KEYSTROKE)
    assert decision.retrained is False
    assert decision.reason == "not_enough_new_samples"
    assert decision.new_live_samples_seen == 2


def test_untrusted_samples_alone_do_not_trigger_retrain(db_session):
    """The poisoning-safety property: enough NEW samples exist, but none are
    trustworthy (all scored below the confidence floor) — must not retrain."""
    user_id = _enroll_and_activate(db_session, "low_confidence_only")
    trained_at = _backdate_active_model(db_session, user_id, hours_ago=2)

    for i in range(3):
        _add_live_vector_with_log(
            db_session, user_id, trained_at + dt.timedelta(seconds=15 * (i + 1)), modality_score=0.1
        )

    decision = RetrainingService(db_session).maybe_retrain(user_id, Modality.KEYSTROKE)
    assert decision.retrained is False
    assert decision.reason == "no_trusted_live_samples"
    assert decision.untrusted_live_samples_skipped == 3


def test_vectors_with_no_matching_log_are_treated_as_untrusted(db_session):
    """A LIVE vector with no corresponding AuthenticationLog (score unknown)
    must not be trusted by default — absence of evidence isn't evidence of trust."""
    user_id = _enroll_and_activate(db_session, "no_log_match")
    trained_at = _backdate_active_model(db_session, user_id, hours_ago=2)

    for i in range(3):
        _add_live_vector_with_log(
            db_session, user_id, trained_at + dt.timedelta(seconds=15 * (i + 1)), modality_score=None
        )

    decision = RetrainingService(db_session).maybe_retrain(user_id, Modality.KEYSTROKE)
    assert decision.retrained is False
    assert decision.reason == "no_trusted_live_samples"
    assert decision.untrusted_live_samples_skipped == 3


def test_trusted_samples_trigger_a_real_retrain(db_session):
    user_id = _enroll_and_activate(db_session, "genuine_drift")
    original_model = ModelRepository(db_session).get_active(user_id, Modality.KEYSTROKE)
    trained_at = _backdate_active_model(db_session, user_id, hours_ago=2)

    for i in range(3):
        _add_live_vector_with_log(
            db_session, user_id, trained_at + dt.timedelta(seconds=15 * (i + 1)), modality_score=0.9
        )

    decision = RetrainingService(db_session).maybe_retrain(user_id, Modality.KEYSTROKE)
    assert decision.retrained is True
    assert decision.trusted_live_samples_used == 3
    assert decision.untrusted_live_samples_skipped == 0
    assert decision.training_result is not None

    new_model = ModelRepository(db_session).get_active(user_id, Modality.KEYSTROKE)
    assert new_model.id != original_model.id
    assert new_model.version == original_model.version + 1
    # 1 enrollment vector + 3 trusted live vectors.
    assert new_model.training_sample_count == 4


def test_poisoning_mix_only_trusted_vectors_are_used(db_session):
    """Mix of high- and low-confidence live samples: only the trusted ones
    should count toward the retrain, proving the filter is selective, not
    all-or-nothing."""
    user_id = _enroll_and_activate(db_session, "mixed_trust")
    trained_at = _backdate_active_model(db_session, user_id, hours_ago=2)

    # 3 trusted (passes the min-new-samples threshold on its own)...
    for i in range(3):
        _add_live_vector_with_log(
            db_session, user_id, trained_at + dt.timedelta(seconds=15 * (i + 1)), modality_score=0.95
        )
    # ...plus 2 low-confidence ones that must be excluded.
    for i in range(3, 5):
        _add_live_vector_with_log(
            db_session, user_id, trained_at + dt.timedelta(seconds=15 * (i + 1)), modality_score=0.05
        )

    decision = RetrainingService(db_session).maybe_retrain(user_id, Modality.KEYSTROKE)
    assert decision.retrained is True
    assert decision.trusted_live_samples_used == 3
    assert decision.untrusted_live_samples_skipped == 2

    new_model = ModelRepository(db_session).get_active(user_id, Modality.KEYSTROKE)
    # 1 enrollment + 3 trusted live — the 2 untrusted ones must NOT be counted.
    assert new_model.training_sample_count == 4


def test_retraining_again_immediately_is_blocked_by_the_interval(db_session):
    """After a successful retrain, trained_at is now 'now' — calling again
    right away must not retrain a second time (no runaway retrain loop)."""
    user_id = _enroll_and_activate(db_session, "no_runaway_loop")
    trained_at = _backdate_active_model(db_session, user_id, hours_ago=2)
    for i in range(3):
        _add_live_vector_with_log(
            db_session, user_id, trained_at + dt.timedelta(seconds=15 * (i + 1)), modality_score=0.9
        )

    service = RetrainingService(db_session)
    first = service.maybe_retrain(user_id, Modality.KEYSTROKE)
    assert first.retrained is True

    second = service.maybe_retrain(user_id, Modality.KEYSTROKE)
    assert second.retrained is False
    assert second.reason == "interval_not_elapsed"
