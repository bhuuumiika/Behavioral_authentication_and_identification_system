"""Continuous identification endpoints - "who is currently using this workstation"."""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_internal_api_key
from app.api.schemas import CandidateScoreResponse, IdentifyRequest, IdentifyResponse
from app.features.pipeline import FeatureExtractionPipeline
from app.services.identification_engine import DEFAULT_UNKNOWN_THRESHOLD, IdentificationEngine

router = APIRouter(
    prefix="/api/identification", tags=["identification"], dependencies=[Depends(require_internal_api_key)]
)

# Identification doesn't need the stateful multi-post buffering enrollment/auth
# use — a single batch of events is enough to extract one window of features
# and score it against every candidate, so a fresh pipeline per call is fine.
_pipeline = FeatureExtractionPipeline()

# Identification has no "claimed user" to attribute events to; this
# placeholder id is never read (IdentificationEngine ignores it — it only
# uses the extracted feature values, not the user_id tag on them).
_UNATTRIBUTED_USER_ID = 0


@router.post("/identify", response_model=IdentifyResponse)
def identify_current_user(payload: IdentifyRequest, db: Session = Depends(get_db)) -> IdentifyResponse:
    window_end = payload.window_end or (
        max(e.timestamp for e in payload.events) if payload.events else dt.datetime.now(dt.timezone.utc)
    )

    extracted = _pipeline.run(user_id=_UNATTRIBUTED_USER_ID, events=payload.events, window_end=window_end)
    canonical_window = min(_pipeline.window_sizes_seconds)

    feature_vectors = {
        vector.modality: vector.features
        for vector in extracted
        if vector.window_size_seconds == canonical_window
    }

    engine = IdentificationEngine(db)
    result = engine.identify(
        feature_vectors, unknown_threshold=payload.unknown_threshold or DEFAULT_UNKNOWN_THRESHOLD
    )

    return IdentifyResponse(
        most_likely_user_id=result.most_likely_user_id,
        most_likely_username=result.most_likely_username,
        confidence=result.confidence,
        is_unknown=result.is_unknown,
        ranked_candidates=[
            CandidateScoreResponse(
                user_id=c.user_id, username=c.username, fused_confidence=c.fused_confidence
            )
            for c in result.ranked_candidates
        ],
    )
