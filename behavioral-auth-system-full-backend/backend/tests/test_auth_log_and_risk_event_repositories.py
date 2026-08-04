from __future__ import annotations

import datetime as dt

from app.db.models.enums import PolicyAction, RiskLevel
from app.repositories.auth_log_repository import AuthenticationLogRepository
from app.repositories.risk_event_repository import RiskEventRepository
from app.repositories.user_repository import UserRepository


def _make_user(db_session, username="judy"):
    return UserRepository(db_session).create(username=username)


def test_list_recent_filters_by_user_and_risk(db_session, now):
    user = _make_user(db_session)
    other = _make_user(db_session, username="kevin")
    repo = AuthenticationLogRepository(db_session)

    repo.create(
        timestamp=now,
        predicted_user_id=user.id,
        actual_user_id=user.id,
        confidence=0.95,
        modality_scores={"keystroke": 0.95, "mouse": 0.9},
        risk_level=RiskLevel.LOW,
        policy_action=PolicyAction.ALLOW,
        reason="Behavior within expected profile bounds.",
    )
    repo.create(
        timestamp=now,
        predicted_user_id=other.id,
        actual_user_id=None,
        confidence=0.42,
        modality_scores={"keystroke": 0.4, "mouse": 0.44},
        risk_level=RiskLevel.HIGH,
        policy_action=PolicyAction.STEP_UP,
        reason="Significant deviation in keystroke rhythm.",
    )
    db_session.commit()

    user_logs = repo.list_recent(predicted_user_id=user.id)
    assert len(user_logs) == 1
    assert user_logs[0].risk_level == RiskLevel.LOW

    high_risk_logs = repo.list_recent(risk_level=RiskLevel.HIGH)
    assert len(high_risk_logs) == 1
    assert high_risk_logs[0].modality_scores == {"keystroke": 0.4, "mouse": 0.44}


def test_average_confidence(db_session, now):
    user = _make_user(db_session)
    repo = AuthenticationLogRepository(db_session)

    for confidence in (0.9, 0.8, 0.7):
        repo.create(
            timestamp=now,
            predicted_user_id=user.id,
            confidence=confidence,
            modality_scores={},
            risk_level=RiskLevel.LOW,
            policy_action=PolicyAction.ALLOW,
            reason="ok",
        )
    db_session.commit()

    assert round(repo.average_confidence(user.id), 4) == 0.8


def test_risk_event_resolution_workflow(db_session, now):
    user = _make_user(db_session)
    auth_repo = AuthenticationLogRepository(db_session)
    risk_repo = RiskEventRepository(db_session)

    log = auth_repo.create(
        timestamp=now,
        predicted_user_id=user.id,
        confidence=0.2,
        modality_scores={"keystroke": 0.2},
        risk_level=RiskLevel.CRITICAL,
        policy_action=PolicyAction.LOCK,
        reason="Confidence collapsed below critical threshold.",
    )
    db_session.commit()

    event = risk_repo.create(
        timestamp=now,
        risk_level=RiskLevel.CRITICAL,
        confidence=0.2,
        contributing_modalities={"keystroke": 0.8, "mouse": 0.2},
        authentication_log_id=log.id,
    )
    db_session.commit()

    unresolved = risk_repo.list_unresolved(min_level=RiskLevel.CRITICAL)
    assert len(unresolved) == 1

    risk_repo.resolve(event.id)
    db_session.commit()

    assert risk_repo.list_unresolved() == []
    assert risk_repo.get(event.id).resolved is True


def test_list_since_filters_by_timestamp(db_session, now):
    repo = RiskEventRepository(db_session)
    repo.create(
        timestamp=now - dt.timedelta(days=2),
        risk_level=RiskLevel.MEDIUM,
        confidence=0.6,
        contributing_modalities={},
    )
    recent = repo.create(
        timestamp=now,
        risk_level=RiskLevel.HIGH,
        confidence=0.4,
        contributing_modalities={},
    )
    db_session.commit()

    results = repo.list_since(since=now - dt.timedelta(hours=1))
    assert [r.id for r in results] == [recent.id]
