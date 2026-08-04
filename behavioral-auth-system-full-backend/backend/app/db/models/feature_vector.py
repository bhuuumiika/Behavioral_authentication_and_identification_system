from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, Enum as SAEnum, ForeignKey, Index, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.db.models.enums import FeatureVectorSource, Modality
from app.db.types import EncryptedJSON

if TYPE_CHECKING:
    from app.db.models.user import User


class FeatureVector(TimestampMixin, Base):
    """
    A single extracted, encrypted feature vector for one user/modality/window.

    This is the primary persisted artifact of the behavioral pipeline — per
    the DATA STORAGE STRATEGY, raw events are never persisted here; only the
    numeric features derived from them. `features` is stored via
    `EncryptedJSON` so the on-disk SQLite file never contains plaintext
    behavioral fingerprints.
    """

    __tablename__ = "feature_vectors"
    __table_args__ = (
        Index("ix_feature_vectors_user_modality_window", "user_id", "modality", "window_start"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    modality: Mapped[Modality] = mapped_column(SAEnum(Modality, native_enum=False, length=32))

    window_start: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_end: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_size_seconds: Mapped[int] = mapped_column(Integer, nullable=False)

    # Encrypted dict of {feature_name: value} — schema is intentionally
    # dynamic since each modality/version contributes different features.
    features: Mapped[dict[str, Any]] = mapped_column(EncryptedJSON, nullable=False)

    source: Mapped[FeatureVectorSource] = mapped_column(
        SAEnum(FeatureVectorSource, native_enum=False, length=32),
        default=FeatureVectorSource.LIVE,
        nullable=False,
    )

    user: Mapped["User"] = relationship(back_populates="feature_vectors")

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<FeatureVector id={self.id} user_id={self.user_id} "
            f"modality={self.modality.value} window=({self.window_start}..{self.window_end})>"
        )
