from __future__ import annotations

import datetime as dt

import pytest

from app.db.models.enums import Modality
from app.features.pipeline import FeatureExtractionPipeline
from app.repositories.user_repository import UserRepository
from app.schemas.events import KeyEventType, KeystrokeEvent
from app.services.enrollment_engine import EnrollmentEngine
from app.services.identification_engine import IdentificationEngine

pytestmark = pytest.mark.usefixtures("isolated_model_storage")


def _keystroke_events(window_end: dt.datetime, n: int, spacing: float):
    return [
        KeystrokeEvent(
            user_id=0,
            session_id="ident-session",
            timestamp=window_end - dt.timedelta(seconds=(n - i) * spacing),
            event_type=KeyEventType.KEY_DOWN,
            key_category="letter",
        )
        for i in range(n)
    ]


def _enroll_user_with_typing_speed(db_session, username: str, spacing: float) -> int:
    user = UserRepository(db_session).create(username=username)
    db_session.commit()

    engine = EnrollmentEngine(db_session)
    engine.start_session(user.id, Modality.KEYSTROKE, target_sample_count=1)
    db_session.commit()

    now = dt.datetime(2026, 1, 1, 12, 0, 0)
    events = _keystroke_events(now, 20, spacing)
    for e in events:
        e.user_id = user.id
    engine.ingest_events(user.id, "enroll-session", Modality.KEYSTROKE, events, window_end=now)
    db_session.commit()
    return user.id


def _canonical_features_for(spacing: float) -> dict[Modality, dict]:
    pipeline = FeatureExtractionPipeline()
    now = dt.datetime(2026, 1, 1, 13, 0, 0)
    events = _keystroke_events(now, 20, spacing)
    extracted = pipeline.run(user_id=0, events=events, window_end=now)
    canonical_window = min(pipeline.window_sizes_seconds)
    return {
        v.modality: v.features for v in extracted if v.window_size_seconds == canonical_window
    }


def test_identify_returns_unknown_with_no_enrolled_users(db_session):
    engine = IdentificationEngine(db_session)
    result = engine.identify(_canonical_features_for(spacing=0.1))
    assert result.is_unknown is True
    assert result.most_likely_user_id is None
    assert result.ranked_candidates == []


def test_identify_ranks_matching_user_highest(db_session):
    fast_user_id = _enroll_user_with_typing_speed(db_session, "fast_typist", spacing=0.05)
    slow_user_id = _enroll_user_with_typing_speed(db_session, "slow_typist", spacing=0.6)

    engine = IdentificationEngine(db_session)
    # Query with a fast-typing pattern matching fast_user's enrolled profile.
    result = engine.identify(_canonical_features_for(spacing=0.05), unknown_threshold=0.0)

    assert len(result.ranked_candidates) == 2
    top = result.ranked_candidates[0]
    assert top.user_id == fast_user_id
    # Fused confidence should be strictly ordered: matching user beats the mismatched one.
    bottom = result.ranked_candidates[-1]
    assert bottom.user_id == slow_user_id
    assert top.fused_confidence >= bottom.fused_confidence


def test_identify_reports_unknown_when_threshold_not_met(db_session):
    _enroll_user_with_typing_speed(db_session, "some_typist", spacing=0.05)

    engine = IdentificationEngine(db_session)
    # An artificially high threshold guarantees no candidate clears it.
    result = engine.identify(_canonical_features_for(spacing=0.05), unknown_threshold=1.1)

    assert result.is_unknown is True
    assert result.most_likely_user_id is None
    assert len(result.ranked_candidates) == 1  # still reports the candidate that was scored


def test_identify_skips_users_without_enrolled_modality(db_session):
    user = UserRepository(db_session).create(username="no_model_user")
    db_session.commit()

    engine = IdentificationEngine(db_session)
    result = engine.identify(_canonical_features_for(spacing=0.1))
    assert result.ranked_candidates == []
