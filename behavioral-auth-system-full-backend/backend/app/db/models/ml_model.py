from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, DateTime, Enum as SAEnum, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.db.models.enums import Modality
from app.db.types import EncryptedJSON

if TYPE_CHECKING:
    from app.db.models.user import User


class MLModel(TimestampMixin, Base):
    """
    Metadata + pointer for one trained, versioned anomaly-detection model.

    The serialized model itself (e.g. an `IsolationForest` joblib dump) lives
    on disk under `file_path`; this row is the source of truth for which
    version is currently active, how it was trained, and its evaluation
    metrics. Only one row per (user_id, modality) should have `active=True`
    at a time — enforced in `ModelRepository`, not at the DB constraint level,
    since flipping active status is a multi-row transactional operation.
    """

    __tablename__ = "ml_models"
    __table_args__ = (
        Index("ix_ml_models_user_modality_active", "user_id", "modality", "active"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    modality: Mapped[Modality] = mapped_column(SAEnum(Modality, native_enum=False, length=32))

    version: Mapped[int] = mapped_column(Integer, nullable=False)
    algorithm: Mapped[str] = mapped_column(String(64), default="isolation_forest", nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)

    trained_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    training_sample_count: Mapped[int] = mapped_column(Integer, nullable=False)

    # Encrypted evaluation metrics / hyperparameters (accuracy, EER, contamination, etc.)
    metrics: Mapped[dict[str, Any]] = mapped_column(EncryptedJSON, nullable=True)
    hyperparameters: Mapped[dict[str, Any]] = mapped_column(EncryptedJSON, nullable=True)

    active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    user: Mapped["User"] = relationship(back_populates="models")

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<MLModel id={self.id} user_id={self.user_id} modality={self.modality.value} "
            f"v{self.version} active={self.active}>"
        )
