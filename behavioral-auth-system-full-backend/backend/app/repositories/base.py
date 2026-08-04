"""
Generic base repository.

Implements the Repository Pattern: every domain-specific repository extends
`BaseRepository[ModelT]` to get standard CRUD for free, and adds its own
domain queries on top. This keeps SQLAlchemy Session/Query usage out of the
service layer (enrollment_engine, authentication_engine, etc.) entirely —
those modules depend only on repository interfaces, which is what makes them
independently unit-testable and swappable (e.g. for a future Postgres
deployment) without touching business logic.
"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    """Generic CRUD repository over a single SQLAlchemy model class."""

    model: type[ModelT]

    def __init__(self, session: Session) -> None:
        self.session = session

    def create(self, **kwargs: Any) -> ModelT:
        instance = self.model(**kwargs)
        self.session.add(instance)
        self.session.flush()
        return instance

    def get(self, id_: int) -> ModelT | None:
        return self.session.get(self.model, id_)

    def get_or_raise(self, id_: int) -> ModelT:
        instance = self.get(id_)
        if instance is None:
            raise LookupError(f"{self.model.__name__} with id={id_} was not found")
        return instance

    def list(self, *, limit: int | None = None, offset: int = 0) -> list[ModelT]:
        stmt = select(self.model).offset(offset)
        if limit is not None:
            stmt = stmt.limit(limit)
        return list(self.session.scalars(stmt).all())

    def update(self, id_: int, **kwargs: Any) -> ModelT:
        instance = self.get_or_raise(id_)
        for key, value in kwargs.items():
            setattr(instance, key, value)
        self.session.flush()
        return instance

    def delete(self, id_: int) -> None:
        instance = self.get_or_raise(id_)
        self.session.delete(instance)
        self.session.flush()

    def count(self) -> int:
        from sqlalchemy import func

        stmt = select(func.count()).select_from(self.model)
        return self.session.scalar(stmt) or 0
