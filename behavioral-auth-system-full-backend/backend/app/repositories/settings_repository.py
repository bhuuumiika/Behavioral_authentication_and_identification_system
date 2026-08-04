from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.db.models.enums import SettingScope
from app.db.models.setting import Setting
from app.repositories.base import BaseRepository


class SettingsRepository(BaseRepository[Setting]):
    model = Setting

    def get_value(
        self, key: str, user_id: int | None = None, default: Any = None
    ) -> Any:
        """
        Resolve a setting value with per-user override precedence: a
        user-scoped setting, if present, wins over the global default.
        """
        if user_id is not None:
            stmt = select(Setting).where(
                Setting.key == key,
                Setting.scope == SettingScope.USER,
                Setting.user_id == user_id,
            )
            user_setting = self.session.scalars(stmt).first()
            if user_setting is not None:
                return user_setting.value

        stmt = select(Setting).where(
            Setting.key == key, Setting.scope == SettingScope.GLOBAL
        )
        global_setting = self.session.scalars(stmt).first()
        return global_setting.value if global_setting is not None else default

    def set_value(
        self, key: str, value: Any, user_id: int | None = None
    ) -> Setting:
        scope = SettingScope.USER if user_id is not None else SettingScope.GLOBAL
        stmt = select(Setting).where(
            Setting.key == key, Setting.scope == scope, Setting.user_id == user_id
        )
        existing = self.session.scalars(stmt).first()
        if existing is not None:
            existing.value = value
            self.session.flush()
            return existing
        return self.create(key=key, scope=scope, user_id=user_id, value=value)

    def list_for_scope(
        self, scope: SettingScope, user_id: int | None = None
    ) -> list[Setting]:
        stmt = select(Setting).where(Setting.scope == scope)
        if scope == SettingScope.USER:
            stmt = stmt.where(Setting.user_id == user_id)
        return list(self.session.scalars(stmt).all())
