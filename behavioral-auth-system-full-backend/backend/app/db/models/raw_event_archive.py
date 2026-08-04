from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import DateTime, Enum as SAEnum, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.db.models.enums import Modality
from app.db.types import EncryptedJSON


class RawEventArchive(TimestampMixin, Base):
    """
    Optional, opt-in storage of anonymized raw behavioral events.

    This table is only ever written to when Research Mode is explicitly
    enabled AND the configured retention policy is RESEARCH_WITH_EXPIRY or
    DEBUG_ONLY (see `RetentionPolicy` / `Settings.default_retention_policy`).
    In the default configuration this table remains empty — feature vectors,
    not raw events, are the system's persistent record of behavior.

    `expires_at` is enforced by a periodic cleanup job in the data_collector
    module, never left to grow unbounded.
    """

    __tablename__ = "raw_event_archive"
    __table_args__ = (
        Index("ix_raw_event_archive_expiry", "expires_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    modality: Mapped[Modality] = mapped_column(SAEnum(Modality, native_enum=False, length=32))
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)

    # Encrypted, and payloads should already be anonymized (no literal
    # keystroke content — timing/metadata only) before reaching this table.
    payload: Mapped[dict[str, Any]] = mapped_column(EncryptedJSON, nullable=False)

    captured_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<RawEventArchive id={self.id} modality={self.modality.value} expires_at={self.expires_at}>"
