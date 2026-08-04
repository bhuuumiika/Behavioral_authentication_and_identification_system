from __future__ import annotations

import datetime as dt

from app.db.models.enums import EnrollmentStatus, Modality
from app.repositories.enrollment_repository import EnrollmentSessionRepository
from app.repositories.user_repository import UserRepository


def _make_user(db_session):
    return UserRepository(db_session).create(username="grace")


def test_create_enrollment_session(db_session, now):
    user = _make_user(db_session)
    repo = EnrollmentSessionRepository(db_session)

    session = repo.create(
        user_id=user.id,
        modality=Modality.KEYSTROKE,
        started_at=now,
        target_sample_count=50,
    )
    db_session.commit()

    assert session.status == EnrollmentStatus.IN_PROGRESS
    assert session.sample_count == 0


def test_get_active_session_only_returns_in_progress(db_session, now):
    user = _make_user(db_session)
    repo = EnrollmentSessionRepository(db_session)
    s1 = repo.create(
        user_id=user.id, modality=Modality.MOUSE, started_at=now, target_sample_count=30
    )
    db_session.commit()

    assert repo.get_active_session(user.id, Modality.MOUSE).id == s1.id

    repo.complete_session(s1.id, sample_count=30)
    db_session.commit()

    assert repo.get_active_session(user.id, Modality.MOUSE) is None


def test_total_completed_samples_aggregates_across_sessions(db_session, now):
    user = _make_user(db_session)
    repo = EnrollmentSessionRepository(db_session)

    s1 = repo.create(
        user_id=user.id, modality=Modality.KEYSTROKE, started_at=now, target_sample_count=20
    )
    s2 = repo.create(
        user_id=user.id,
        modality=Modality.KEYSTROKE,
        started_at=now + dt.timedelta(days=1),
        target_sample_count=20,
    )
    db_session.commit()

    repo.complete_session(s1.id, sample_count=20)
    repo.complete_session(s2.id, sample_count=15)
    db_session.commit()

    assert repo.total_completed_samples(user.id, Modality.KEYSTROKE) == 35


def test_mark_insufficient(db_session, now):
    user = _make_user(db_session)
    repo = EnrollmentSessionRepository(db_session)
    s1 = repo.create(
        user_id=user.id,
        modality=Modality.GUI_INTERACTION,
        started_at=now,
        target_sample_count=10,
    )
    db_session.commit()

    updated = repo.mark_insufficient(s1.id)
    assert updated.status == EnrollmentStatus.INSUFFICIENT_DATA
