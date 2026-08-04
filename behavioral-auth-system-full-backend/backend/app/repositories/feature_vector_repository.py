from __future__ import annotations

import datetime as dt

from sqlalchemy import select

from app.db.models.enums import FeatureVectorSource, Modality
from app.db.models.feature_vector import FeatureVector
from app.repositories.base import BaseRepository


class FeatureVectorRepository(BaseRepository[FeatureVector]):
    model = FeatureVector

    def list_for_user(
        self,
        user_id: int,
        modality: Modality | None = None,
        source: FeatureVectorSource | None = None,
        since: dt.datetime | None = None,
        limit: int | None = None,
    ) -> list[FeatureVector]:
        stmt = select(FeatureVector).where(FeatureVector.user_id == user_id)
        if modality is not None:
            stmt = stmt.where(FeatureVector.modality == modality)
        if source is not None:
            stmt = stmt.where(FeatureVector.source == source)
        if since is not None:
            stmt = stmt.where(FeatureVector.window_start >= since)
        stmt = stmt.order_by(FeatureVector.window_start.desc())
        if limit is not None:
            stmt = stmt.limit(limit)
        return list(self.session.scalars(stmt).all())

    def latest_for_user(self, user_id: int, modality: Modality) -> FeatureVector | None:
        vectors = self.list_for_user(user_id, modality=modality, limit=1)
        return vectors[0] if vectors else None

    def enrollment_vectors(self, user_id: int, modality: Modality) -> list[FeatureVector]:
        return self.list_for_user(
            user_id, modality=modality, source=FeatureVectorSource.ENROLLMENT
        )

    def purge_older_than(self, cutoff: dt.datetime) -> int:
        """Delete feature vectors older than `cutoff`. Returns rows deleted."""
        stmt = select(FeatureVector).where(FeatureVector.window_start < cutoff)
        stale = list(self.session.scalars(stmt).all())
        for vector in stale:
            self.session.delete(vector)
        self.session.flush()
        return len(stale)
