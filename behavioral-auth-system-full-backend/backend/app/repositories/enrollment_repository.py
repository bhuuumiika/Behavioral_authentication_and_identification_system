from __future__ import annotations

import datetime as dt

from sqlalchemy import select

from app.db.models.enrollment import EnrollmentSession
from app.db.models.enums import EnrollmentStatus, Modality
from app.repositories.base import BaseRepository


class EnrollmentSessionRepository(BaseRepository[EnrollmentSession]):
    model = EnrollmentSession

    def list_for_user(
        self, user_id: int, modality: Modality | None = None
    ) -> list[EnrollmentSession]:
        stmt = select(EnrollmentSession).where(EnrollmentSession.user_id == user_id)
        if modality is not None:
            stmt = stmt.where(EnrollmentSession.modality == modality)
        stmt = stmt.order_by(EnrollmentSession.started_at.asc())
        return list(self.session.scalars(stmt).all())

    def get_active_session(self, user_id: int, modality: Modality) -> EnrollmentSession | None:
        stmt = select(EnrollmentSession).where(
            EnrollmentSession.user_id == user_id,
            EnrollmentSession.modality == modality,
            EnrollmentSession.status == EnrollmentStatus.IN_PROGRESS,
        )
        return self.session.scalars(stmt).first()

    def total_completed_samples(self, user_id: int, modality: Modality) -> int:
        sessions = self.list_for_user(user_id, modality)
        return sum(
            s.sample_count for s in sessions if s.status == EnrollmentStatus.COMPLETED
        )

    def complete_session(self, session_id: int, sample_count: int) -> EnrollmentSession:
        return self.update(
            session_id,
            sample_count=sample_count,
            status=EnrollmentStatus.COMPLETED,
            completed_at=dt.datetime.now(dt.timezone.utc),
        )

    def mark_insufficient(self, session_id: int) -> EnrollmentSession:
        return self.update(session_id, status=EnrollmentStatus.INSUFFICIENT_DATA)
