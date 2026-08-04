"""Continuous authentication endpoints - the CONTINUOUS AUTHENTICATION loop surfaced over HTTP."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_internal_api_key
from app.api.schemas import AuthenticationLogResponse, AuthTickRequest, AuthTickResponse
from app.repositories.auth_log_repository import AuthenticationLogRepository
from app.services.authentication_engine import AuthenticationEngine
from app.services.data_collector import DataCollector

router = APIRouter(prefix="/api/auth", tags=["authentication"], dependencies=[Depends(require_internal_api_key)])

# Same reasoning as the enrollment collector: raw events must accumulate
# across many small posts, so this buffer is a process-wide singleton.
_shared_data_collector = DataCollector()


@router.post("/tick", response_model=AuthTickResponse)
def run_authentication_tick(payload: AuthTickRequest, db: Session = Depends(get_db)) -> AuthTickResponse:
    engine = AuthenticationEngine(db, data_collector=_shared_data_collector)
    result = engine.run_tick(
        user_id=payload.user_id,
        session_id=payload.session_id,
        events=payload.events,
        window_end=payload.window_end,
    )
    db.commit()

    return AuthTickResponse(
        has_signal=result.has_signal,
        fused_confidence=result.fused_confidence,
        risk_level=result.risk_level.value if result.risk_level else None,
        policy_action=result.policy_action,
        reason=result.reason,
        modality_scores={m.value: s for m, s in result.modality_scores.items()}
        if result.modality_scores
        else None,
        authentication_log_id=result.authentication_log_id,
        risk_event_id=result.risk_event_id,
    )


@router.get("/current/{user_id}", response_model=AuthenticationLogResponse)
def get_current_authentication_state(user_id: int, db: Session = Depends(get_db)) -> AuthenticationLogResponse:
    repo = AuthenticationLogRepository(db)
    log = repo.latest_for_user(user_id)
    if log is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No authentication history yet for user_id={user_id}.",
        )
    return AuthenticationLogResponse(
        id=log.id,
        timestamp=log.timestamp,
        predicted_user_id=log.predicted_user_id,
        confidence=log.confidence,
        risk_level=log.risk_level.value,
        policy_action=log.policy_action.value,
        reason=log.reason,
    )
