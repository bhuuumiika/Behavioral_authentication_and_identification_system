from __future__ import annotations

import datetime as dt

from sqlalchemy import select

from app.db.models.enums import RiskLevel
from app.db.models.risk_event import RiskEvent
from app.repositories.base import BaseRepository


class RiskEventRepository(BaseRepository[RiskEvent]):
    model = RiskEvent

    def list_unresolved(self, min_level: RiskLevel | None = None) -> list[RiskEvent]:
        stmt = select(RiskEvent).where(RiskEvent.resolved.is_(False))
        if min_level is not None:
            stmt = stmt.where(RiskEvent.risk_level == min_level)
        stmt = stmt.order_by(RiskEvent.timestamp.desc())
        return list(self.session.scalars(stmt).all())

    def list_since(self, since: dt.datetime) -> list[RiskEvent]:
        stmt = (
            select(RiskEvent)
            .where(RiskEvent.timestamp >= since)
            .order_by(RiskEvent.timestamp.desc())
        )
        return list(self.session.scalars(stmt).all())

    def resolve(self, risk_event_id: int) -> RiskEvent:
        return self.update(
            risk_event_id, resolved=True, resolved_at=dt.datetime.now(dt.timezone.utc)
        )
