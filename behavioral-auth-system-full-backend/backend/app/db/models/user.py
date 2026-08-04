from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Enum as SAEnum
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.db.models.enums import UserStatus

if TYPE_CHECKING:
    from app.db.models.auth_log import AuthenticationLog
    from app.db.models.enrollment import EnrollmentSession
    from app.db.models.feature_vector import FeatureVector
    from app.db.models.ml_model import MLModel


class User(TimestampMixin, Base):
    """An enrolled user of a shared workstation."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    email: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[UserStatus] = mapped_column(
        SAEnum(UserStatus, native_enum=False, length=32),
        default=UserStatus.PENDING_ENROLLMENT,
        nullable=False,
    )

    enrollment_sessions: Mapped[list["EnrollmentSession"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    feature_vectors: Mapped[list["FeatureVector"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    models: Mapped[list["MLModel"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    authentication_logs_as_predicted: Mapped[list["AuthenticationLog"]] = relationship(
        back_populates="predicted_user",
        foreign_keys="AuthenticationLog.predicted_user_id",
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<User id={self.id} username={self.username!r} status={self.status.value}>"
