from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, DateTime, Enum as SAEnum, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.db.models.enums import RiskLevel
from app.db.types import EncryptedJSON

if TYPE_CHECKING:
    from app.db.models.auth_log import AuthenticationLog


class RiskEvent(TimestampMixin, Base):
    """
    A notable risk escalation (medium/high/critical), separate from the
    routine per-tick AuthenticationLog stream.

    Every RiskEvent references the AuthenticationLog row that triggered it,
    and carries an explainable breakdown of which modalities contributed to
    the elevated risk (per RISK ENGINE requirements) plus an optional
    `evidence_ref` pointing to any preserved evidence (e.g. a screenshot path
    saved by the Windows Control Module on CRITICAL risk).
    """

    __tablename__ = "risk_events"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    timestamp: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)

    risk_level: Mapped[RiskLevel] = mapped_column(
        SAEnum(RiskLevel, native_enum=False, length=16), index=True
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False)

    contributing_modalities: Mapped[dict[str, Any]] = mapped_column(EncryptedJSON, nullable=False)
    evidence_ref: Mapped[str | None] = mapped_column(String(512), nullable=True)

    authentication_log_id: Mapped[int | None] = mapped_column(
        ForeignKey("authentication_logs.id", ondelete="SET NULL"), nullable=True
    )

    resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    resolved_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    authentication_log: Mapped["AuthenticationLog"] = relationship(back_populates="risk_events")

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<RiskEvent id={self.id} level={self.risk_level.value} "
            f"confidence={self.confidence:.3f} resolved={self.resolved}>"
        )
