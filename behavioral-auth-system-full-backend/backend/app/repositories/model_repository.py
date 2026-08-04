from __future__ import annotations

from sqlalchemy import select

from app.db.models.enums import Modality
from app.db.models.ml_model import MLModel
from app.repositories.base import BaseRepository


class ModelRepository(BaseRepository[MLModel]):
    model = MLModel

    def get_active(self, user_id: int, modality: Modality) -> MLModel | None:
        stmt = select(MLModel).where(
            MLModel.user_id == user_id,
            MLModel.modality == modality,
            MLModel.active.is_(True),
        )
        return self.session.scalars(stmt).first()

    def list_versions(self, user_id: int, modality: Modality) -> list[MLModel]:
        stmt = (
            select(MLModel)
            .where(MLModel.user_id == user_id, MLModel.modality == modality)
            .order_by(MLModel.version.desc())
        )
        return list(self.session.scalars(stmt).all())

    def next_version_number(self, user_id: int, modality: Modality) -> int:
        versions = self.list_versions(user_id, modality)
        return (versions[0].version + 1) if versions else 1

    def activate(self, model_id: int) -> MLModel:
        """
        Activate the given model version, deactivating any other active
        version for the same (user, modality). This is the one place model
        activation state changes, keeping the "single active model" invariant
        centralized rather than scattered across callers.
        """
        target = self.get_or_raise(model_id)
        stmt = select(MLModel).where(
            MLModel.user_id == target.user_id,
            MLModel.modality == target.modality,
            MLModel.active.is_(True),
            MLModel.id != target.id,
        )
        for other in self.session.scalars(stmt).all():
            other.active = False
        target.active = True
        self.session.flush()
        return target

    def rollback_to_previous(self, user_id: int, modality: Modality) -> MLModel | None:
        """Activate the second-most-recent version, if one exists."""
        versions = self.list_versions(user_id, modality)
        if len(versions) < 2:
            return None
        return self.activate(versions[1].id)
