from __future__ import annotations

from app.db.models.enums import SettingScope
from app.repositories.settings_repository import SettingsRepository
from app.repositories.user_repository import UserRepository


def test_global_setting_round_trip(db_session):
    repo = SettingsRepository(db_session)
    repo.set_value("sampling_rate_hz", 10)
    db_session.commit()

    assert repo.get_value("sampling_rate_hz") == 10


def test_get_value_returns_default_when_missing(db_session):
    repo = SettingsRepository(db_session)
    assert repo.get_value("nonexistent_key", default="fallback") == "fallback"


def test_user_scoped_override_takes_precedence_over_global(db_session):
    user = UserRepository(db_session).create(username="linda")
    db_session.commit()

    repo = SettingsRepository(db_session)
    repo.set_value("lock_timeout_seconds", 300)
    repo.set_value("lock_timeout_seconds", 120, user_id=user.id)
    db_session.commit()

    assert repo.get_value("lock_timeout_seconds") == 300
    assert repo.get_value("lock_timeout_seconds", user_id=user.id) == 120


def test_set_value_updates_existing_setting_in_place(db_session):
    repo = SettingsRepository(db_session)
    first = repo.set_value("fusion_weights", {"keystroke": 0.5, "mouse": 0.5})
    db_session.commit()

    repo.set_value("fusion_weights", {"keystroke": 0.7, "mouse": 0.3})
    db_session.commit()

    assert repo.get_value("fusion_weights") == {"keystroke": 0.7, "mouse": 0.3}
    # Confirm it updated in place rather than creating a duplicate row.
    assert len(repo.list_for_scope(SettingScope.GLOBAL)) == 1
    assert repo.get(first.id).value == {"keystroke": 0.7, "mouse": 0.3}
