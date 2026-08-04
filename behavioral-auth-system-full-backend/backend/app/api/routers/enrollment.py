"""Enrollment endpoints - the ENROLLMENT PHASE surfaced over HTTP."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_internal_api_key
from app.api.schemas import (
    EnrollmentIngestRequest,
    EnrollmentIngestResponse,
    EnrollmentStartRequest,
    EnrollmentStartResponse,
    EnrollmentStatusResponse,
    ModalityProgress,
)
from app.services.data_collector import DataCollector
from app.services.enrollment_engine import EnrollmentEngine

router = APIRouter(
    prefix="/api/enrollment", tags=["enrollment"], dependencies=[Depends(require_internal_api_key)]
)

# Raw event buffering must persist across the many small POSTs Electron makes
# during one enrollment session, so this collector is a process-wide
# singleton rather than something constructed fresh per-request.
_shared_data_collector = DataCollector()


def _engine(db: Session) -> EnrollmentEngine:
    return EnrollmentEngine(db, data_collector=_shared_data_collector)


@router.post("/start", response_model=EnrollmentStartResponse, status_code=status.HTTP_201_CREATED)
def start_enrollment(
    payload: EnrollmentStartRequest, db: Session = Depends(get_db)
) -> EnrollmentStartResponse:
    engine = _engine(db)
    try:
        session = engine.start_session(
            user_id=payload.user_id,
            modality=payload.modality,
            target_sample_count=payload.target_sample_count,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    db.commit()

    return EnrollmentStartResponse(
        enrollment_session_id=session.id,
        user_id=session.user_id,
        modality=session.modality,
        target_sample_count=session.target_sample_count,
        status=session.status.value,
    )


@router.post("/events", response_model=EnrollmentIngestResponse)
def ingest_enrollment_events(
    payload: EnrollmentIngestRequest, db: Session = Depends(get_db)
) -> EnrollmentIngestResponse:
    engine = _engine(db)
    try:
        result = engine.ingest_events(
            user_id=payload.user_id,
            electron_session_id=payload.session_id,
            modality=payload.modality,
            events=payload.events,
            window_end=payload.window_end,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    db.commit()

    return EnrollmentIngestResponse(
        enrollment_session_id=result.enrollment_session_id,
        modality=result.modality,
        sample_count=result.sample_count,
        target_sample_count=result.target_sample_count,
        vectors_persisted=result.vectors_persisted,
        session_completed=result.session_completed,
        user_activated=result.user_activated,
        training_metrics=result.training_metrics,
    )


@router.get("/status/{user_id}", response_model=EnrollmentStatusResponse)
def get_enrollment_status(user_id: int, db: Session = Depends(get_db)) -> EnrollmentStatusResponse:
    engine = _engine(db)
    status_by_modality = engine.get_status(user_id)
    return EnrollmentStatusResponse(
        user_id=user_id,
        modalities={
            modality.value: ModalityProgress(**progress)
            for modality, progress in status_by_modality.items()
        },
    )


@router.post(
    "/abandon/{enrollment_session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
)
def abandon_enrollment(enrollment_session_id: int, db: Session = Depends(get_db)) -> None:
    engine = _engine(db)
    try:
        engine.abandon_session(enrollment_session_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    db.commit()
