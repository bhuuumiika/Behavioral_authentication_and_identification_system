from __future__ import annotations

import datetime as dt

from sqlalchemy import select

from app.db.models.auth_log import AuthenticationLog
from app.db.models.enums import RiskLevel
from app.repositories.base import BaseRepository


class AuthenticationLogRepository(BaseRepository[AuthenticationLog]):
    model = AuthenticationLog

    def list_recent(
        self,
        limit: int = 100,
        predicted_user_id: int | None = None,
        risk_level: RiskLevel | None = None,
        since: dt.datetime | None = None,
    ) -> list[AuthenticationLog]:
        stmt = select(AuthenticationLog)
        if predicted_user_id is not None:
            stmt = stmt.where(AuthenticationLog.predicted_user_id == predicted_user_id)
        if risk_level is not None:
            stmt = stmt.where(AuthenticationLog.risk_level == risk_level)
        if since is not None:
            stmt = stmt.where(AuthenticationLog.timestamp >= since)
        stmt = stmt.order_by(AuthenticationLog.timestamp.desc()).limit(limit)
        return list(self.session.scalars(stmt).all())

    def latest_for_user(self, user_id: int) -> AuthenticationLog | None:
        logs = self.list_recent(limit=1, predicted_user_id=user_id)
        return logs[0] if logs else None

    def average_confidence(self, user_id: int, since: dt.datetime | None = None) -> float | None:
        logs = self.list_recent(limit=10_000, predicted_user_id=user_id, since=since)
        if not logs:
            return None
        return sum(log.confidence for log in logs) / len(logs)
