from __future__ import annotations

from app.db.models.enums import UserStatus
from app.repositories.user_repository import UserRepository


def test_create_and_get_user(db_session):
    repo = UserRepository(db_session)
    user = repo.create(username="alice", full_name="Alice Example")
    db_session.commit()

    fetched = repo.get(user.id)
    assert fetched is not None
    assert fetched.username == "alice"
    assert fetched.status == UserStatus.PENDING_ENROLLMENT


def test_get_by_username(db_session):
    repo = UserRepository(db_session)
    repo.create(username="bob")
    db_session.commit()

    assert repo.get_by_username("bob") is not None
    assert repo.get_by_username("nonexistent") is None


def test_list_active_filters_by_status(db_session):
    repo = UserRepository(db_session)
    active = repo.create(username="carol", status=UserStatus.ACTIVE)
    repo.create(username="dave", status=UserStatus.DISABLED)
    db_session.commit()

    active_users = repo.list_active()
    assert [u.id for u in active_users] == [active.id]


def test_set_status_updates_user(db_session):
    repo = UserRepository(db_session)
    user = repo.create(username="erin")
    db_session.commit()

    updated = repo.set_status(user.id, UserStatus.ACTIVE)
    assert updated.status == UserStatus.ACTIVE


def test_username_uniqueness_enforced(db_session):
    import pytest
    from sqlalchemy.exc import IntegrityError

    repo = UserRepository(db_session)
    repo.create(username="frank")
    db_session.commit()

    with pytest.raises(IntegrityError):
        repo.create(username="frank")
    db_session.rollback()
