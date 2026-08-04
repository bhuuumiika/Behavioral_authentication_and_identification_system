from __future__ import annotations

from app.db.models.enums import Modality
from app.repositories.model_repository import ModelRepository
from app.repositories.user_repository import UserRepository


def _make_user(db_session):
    return UserRepository(db_session).create(username="ivan")


def test_next_version_number_increments(db_session, now):
    user = _make_user(db_session)
    repo = ModelRepository(db_session)

    assert repo.next_version_number(user.id, Modality.KEYSTROKE) == 1

    repo.create(
        user_id=user.id,
        modality=Modality.KEYSTROKE,
        version=1,
        file_path="/models/ivan_keystroke_v1.joblib",
        trained_at=now,
        training_sample_count=100,
    )
    db_session.commit()

    assert repo.next_version_number(user.id, Modality.KEYSTROKE) == 2


def test_activate_deactivates_previous_active_version(db_session, now):
    user = _make_user(db_session)
    repo = ModelRepository(db_session)

    v1 = repo.create(
        user_id=user.id,
        modality=Modality.MOUSE,
        version=1,
        file_path="/models/v1.joblib",
        trained_at=now,
        training_sample_count=50,
        active=True,
    )
    v2 = repo.create(
        user_id=user.id,
        modality=Modality.MOUSE,
        version=2,
        file_path="/models/v2.joblib",
        trained_at=now,
        training_sample_count=80,
        active=False,
    )
    db_session.commit()

    repo.activate(v2.id)
    db_session.commit()

    assert repo.get(v1.id).active is False
    assert repo.get(v2.id).active is True
    assert repo.get_active(user.id, Modality.MOUSE).id == v2.id


def test_rollback_to_previous_activates_second_most_recent(db_session, now):
    user = _make_user(db_session)
    repo = ModelRepository(db_session)

    repo.create(
        user_id=user.id,
        modality=Modality.GUI_INTERACTION,
        version=1,
        file_path="/models/v1.joblib",
        trained_at=now,
        training_sample_count=50,
        active=False,
    )
    v2 = repo.create(
        user_id=user.id,
        modality=Modality.GUI_INTERACTION,
        version=2,
        file_path="/models/v2.joblib",
        trained_at=now,
        training_sample_count=80,
        active=True,
    )
    db_session.commit()

    rolled_back = repo.rollback_to_previous(user.id, Modality.GUI_INTERACTION)
    db_session.commit()

    assert rolled_back.version == 1
    assert repo.get(v2.id).active is False


def test_rollback_returns_none_with_single_version(db_session, now):
    user = _make_user(db_session)
    repo = ModelRepository(db_session)
    repo.create(
        user_id=user.id,
        modality=Modality.SESSION_CONTEXT,
        version=1,
        file_path="/models/only.joblib",
        trained_at=now,
        training_sample_count=10,
        active=True,
    )
    db_session.commit()

    assert repo.rollback_to_previous(user.id, Modality.SESSION_CONTEXT) is None
