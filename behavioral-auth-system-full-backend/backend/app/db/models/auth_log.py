from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, Enum as SAEnum, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.db.models.enums import PolicyAction, RiskLevel
from app.db.types import EncryptedJSON

if TYPE_CHECKING:
    from app.db.models.risk_event import RiskEvent
    from app.db.models.user import User


class AuthenticationLog(TimestampMixin, Base):
    """
    Immutable audit record of a single continuous-authentication decision cycle.

    One row is written per authentication interval tick, capturing the fused
    confidence, per-modality contribution, the resulting risk level, and the
    policy action that was triggered — satisfying both the LOGGING and
    EXPLAINABILITY requirements.
    """

    __tablename__ = "authentication_logs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    timestamp: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)

    predicted_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    actual_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    modality_scores: Mapped[dict[str, Any]] = mapped_column(EncryptedJSON, nullable=False)

    risk_level: Mapped[RiskLevel] = mapped_column(SAEnum(RiskLevel, native_enum=False, length=16))
    policy_action: Mapped[PolicyAction] = mapped_column(
        SAEnum(PolicyAction, native_enum=False, length=16)
    )
    reason: Mapped[str] = mapped_column(String(512), nullable=False)

    predicted_user: Mapped["User"] = relationship(
        back_populates="authentication_logs_as_predicted",
        foreign_keys=[predicted_user_id],
    )
    risk_events: Mapped[list["RiskEvent"]] = relationship(back_populates="authentication_log")

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<AuthenticationLog id={self.id} predicted_user_id={self.predicted_user_id} "
            f"confidence={self.confidence:.3f} risk={self.risk_level.value} "
            f"action={self.policy_action.value}>"
        )
