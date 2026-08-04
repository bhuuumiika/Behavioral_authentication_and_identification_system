from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum as SAEnum, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.db.models.enums import EnrollmentStatus, Modality

if TYPE_CHECKING:
    from app.db.models.user import User


class EnrollmentSession(TimestampMixin, Base):
    """
    Tracks one enrollment pass for a single (user, modality) pair.

    Enrollment happens over multiple sessions per the spec ("Collect
    behavioral samples over multiple sessions") — each row here represents
    one such session, and `EnrollmentEngine` aggregates across sessions to
    decide when enough data exists to train an initial model.
    """

    __tablename__ = "enrollment_sessions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    modality: Mapped[Modality] = mapped_column(SAEnum(Modality, native_enum=False, length=32))

    started_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    sample_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    target_sample_count: Mapped[int] = mapped_column(Integer, nullable=False)

    status: Mapped[EnrollmentStatus] = mapped_column(
        SAEnum(EnrollmentStatus, native_enum=False, length=32),
        default=EnrollmentStatus.IN_PROGRESS,
        nullable=False,
    )

    user: Mapped["User"] = relationship(back_populates="enrollment_sessions")

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<EnrollmentSession id={self.id} user_id={self.user_id} "
            f"modality={self.modality.value} status={self.status.value}>"
        )
