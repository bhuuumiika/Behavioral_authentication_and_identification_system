from __future__ import annotations

from typing import Any

from sqlalchemy import Enum as SAEnum, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.db.models.enums import SettingScope
from app.db.types import EncryptedJSON


class Setting(TimestampMixin, Base):
    """
    A single configuration entry (window size, sampling rate, thresholds,
    fusion weights, lock timeout, notification settings, etc.).

    Settings are either GLOBAL (`user_id` is NULL) or scoped to a specific
    user (e.g. a per-user override of the lock threshold). The composite
    primary key of (key, scope, user_id) allows the same key name to exist
    once globally and once per user without collision.
    """

    __tablename__ = "settings"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    scope: Mapped[SettingScope] = mapped_column(
        SAEnum(SettingScope, native_enum=False, length=16),
        default=SettingScope.GLOBAL,
        nullable=False,
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )

    # Value is stored encrypted-JSON so it can hold scalars, lists, or dicts
    # uniformly (e.g. a single float threshold vs. a fusion-weights mapping).
    value: Mapped[Any] = mapped_column(EncryptedJSON, nullable=False)

    __table_args__ = ()

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Setting key={self.key!r} scope={self.scope.value} user_id={self.user_id}>"
