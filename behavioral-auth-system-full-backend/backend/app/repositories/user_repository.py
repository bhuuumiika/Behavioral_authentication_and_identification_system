from __future__ import annotations

from sqlalchemy import select

from app.db.models.enums import UserStatus
from app.db.models.user import User
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    model = User

    def get_by_username(self, username: str) -> User | None:
        stmt = select(User).where(User.username == username)
        return self.session.scalars(stmt).first()

    def list_active(self) -> list[User]:
        stmt = select(User).where(User.status == UserStatus.ACTIVE)
        return list(self.session.scalars(stmt).all())

    def list_by_status(self, status: UserStatus) -> list[User]:
        stmt = select(User).where(User.status == status)
        return list(self.session.scalars(stmt).all())

    def set_status(self, user_id: int, status: UserStatus) -> User:
        return self.update(user_id, status=status)
