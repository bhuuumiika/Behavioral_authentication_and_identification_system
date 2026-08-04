"""Model management endpoints - versioning, retraining, rollback, and restore."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_internal_api_key
from app.api.schemas import (
    ActivateVersionRequest,
    ActivateVersionResponse,
    ModelVersionResponse,
    RetrainRequest,
    RetrainResponse,
    RollbackResponse,
)
from app.db.models.enums import FeatureVectorSource, Modality
from app.ml.model_manager import ModelManager
from app.repositories.feature_vector_repository import FeatureVectorRepository
from app.repositories.model_repository import ModelRepository

router = APIRouter(
    prefix="/api/models", tags=["models"], dependencies=[Depends(require_internal_api_key)]
)


@router.get("/{user_id}/{modality}/versions", response_model=list[ModelVersionResponse])
def list_model_versions(
    user_id: int, modality: Modality, db: Session = Depends(get_db)
) -> list[ModelVersionResponse]:
    manager = ModelManager(db)
    return [ModelVersionResponse(**v) for v in manager.list_versions(user_id, modality)]


@router.post("/{user_id}/{modality}/retrain", response_model=RetrainResponse)
def retrain_model(
    user_id: int, modality: Modality, payload: RetrainRequest, db: Session = Depends(get_db)
) -> RetrainResponse:
    """
    Retrains a new model version from the user's historical feature vectors
    for this modality. Always includes ENROLLMENT-tagged vectors; optionally
    also includes recent LIVE-tagged vectors for an incremental-style update
    that incorporates behavior observed since enrollment completed.
    """
    feature_repo = FeatureVectorRepository(db)
    pipeline_window = _canonical_window()

    enrollment_vectors = feature_repo.enrollment_vectors(user_id, modality)
    feature_dicts = [v.features for v in enrollment_vectors if v.window_size_seconds == pipeline_window]

    if payload.include_live_data:
        live_vectors = feature_repo.list_for_user(
            user_id, modality=modality, source=FeatureVectorSource.LIVE
        )
        feature_dicts.extend(
            v.features for v in live_vectors if v.window_size_seconds == pipeline_window
        )

    if not feature_dicts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"No feature vectors available to retrain user_id={user_id}, modality={modality.value}.",
        )

    manager = ModelManager(db)
    try:
        result = manager.train(user_id, modality, feature_dicts)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    db.commit()

    return RetrainResponse(
        model_id=result["model_id"],
        version=result["version"],
        algorithm=result["algorithm"],
        active=result["active"],
        training_sample_count=len(feature_dicts),
        metrics=result["metrics"],
    )


@router.post("/{user_id}/{modality}/rollback", response_model=RollbackResponse)
def rollback_model(user_id: int, modality: Modality, db: Session = Depends(get_db)) -> RollbackResponse:
    manager = ModelManager(db)
    rolled_back = manager.rollback(user_id, modality)
    db.commit()

    active = ModelRepository(db).get_active(user_id, modality)
    return RollbackResponse(rolled_back=rolled_back, active_version=active.version if active else None)


@router.post("/{user_id}/{modality}/activate", response_model=ActivateVersionResponse)
def activate_model_version(
    user_id: int, modality: Modality, payload: ActivateVersionRequest, db: Session = Depends(get_db)
) -> ActivateVersionResponse:
    """The RESTORE operation: explicitly reactivate a specific historical version."""
    manager = ModelManager(db)
    activated = manager.activate_version(user_id, modality, payload.version)
    db.commit()

    active = ModelRepository(db).get_active(user_id, modality)
    return ActivateVersionResponse(activated=activated, active_version=active.version if active else None)


def _canonical_window() -> int:
    from app.features.pipeline import FeatureExtractionPipeline

    return min(FeatureExtractionPipeline().window_sizes_seconds)
