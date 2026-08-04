"""API-layer request/response schemas (distinct from the raw event wire format in app.schemas.events)."""
from __future__ import annotations

import datetime as dt
from typing import Annotated, Any, Union

from pydantic import BaseModel, Field

from app.db.models.enums import Modality, UserStatus
from app.schemas.events import (
    ApplicationUsageEvent,
    GuiInteractionEvent,
    KeystrokeEvent,
    MouseEvent,
    SessionContextEvent,
)

AnyRawEvent = Annotated[
    Union[
        KeystrokeEvent,
        MouseEvent,
        ApplicationUsageEvent,
        SessionContextEvent,
        GuiInteractionEvent,
    ],
    Field(discriminator="modality"),
]


# --------------------------------------------------------------------------
# Users
# --------------------------------------------------------------------------
class UserCreateRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    full_name: str | None = None
    email: str | None = None


class UserResponse(BaseModel):
    id: int
    username: str
    full_name: str | None
    email: str | None
    status: UserStatus
    created_at: dt.datetime

    model_config = {"from_attributes": True}


# --------------------------------------------------------------------------
# Enrollment
# --------------------------------------------------------------------------
class EnrollmentStartRequest(BaseModel):
    user_id: int
    modality: Modality
    target_sample_count: int | None = Field(
        default=None, description="Overrides the default per-modality enrollment target"
    )


class EnrollmentStartResponse(BaseModel):
    enrollment_session_id: int
    user_id: int
    modality: Modality
    target_sample_count: int
    status: str


class EnrollmentIngestRequest(BaseModel):
    user_id: int
    session_id: str
    modality: Modality
    events: list[AnyRawEvent]
    window_end: dt.datetime | None = None


class EnrollmentIngestResponse(BaseModel):
    enrollment_session_id: int
    modality: Modality
    sample_count: int
    target_sample_count: int
    vectors_persisted: int
    session_completed: bool
    user_activated: bool
    training_metrics: dict[str, Any] | None = None


class ModalityProgress(BaseModel):
    sessions_completed: int
    total_samples_collected: int
    target_sample_count: int
    in_progress: bool
    has_active_model: bool
    model_version: int | None


class EnrollmentStatusResponse(BaseModel):
    user_id: int
    modalities: dict[str, ModalityProgress]


# --------------------------------------------------------------------------
# Generic error shape (used by exception handlers in main.py)
# --------------------------------------------------------------------------
class ErrorResponse(BaseModel):
    detail: str


# --------------------------------------------------------------------------
# Continuous Authentication
# --------------------------------------------------------------------------
class AuthTickRequest(BaseModel):
    user_id: int
    session_id: str
    events: list[AnyRawEvent]
    window_end: dt.datetime | None = None


class AuthTickResponse(BaseModel):
    has_signal: bool
    fused_confidence: float | None = None
    risk_level: str | None = None
    policy_action: str | None = None
    reason: str | None = None
    modality_scores: dict[str, float] | None = None
    authentication_log_id: int | None = None
    risk_event_id: int | None = None


class AuthenticationLogResponse(BaseModel):
    id: int
    timestamp: dt.datetime
    predicted_user_id: int | None
    confidence: float
    risk_level: str
    policy_action: str
    reason: str

    model_config = {"from_attributes": True}


# --------------------------------------------------------------------------
# Identification
# --------------------------------------------------------------------------
class IdentifyRequest(BaseModel):
    session_id: str
    events: list[AnyRawEvent]
    window_end: dt.datetime | None = None
    unknown_threshold: float | None = None


class CandidateScoreResponse(BaseModel):
    user_id: int
    username: str
    fused_confidence: float


class IdentifyResponse(BaseModel):
    most_likely_user_id: int | None
    most_likely_username: str | None
    confidence: float
    is_unknown: bool
    ranked_candidates: list[CandidateScoreResponse]


# --------------------------------------------------------------------------
# Model Management
# --------------------------------------------------------------------------
class ModelVersionResponse(BaseModel):
    id: int
    version: int
    algorithm: str
    trained_at: dt.datetime
    training_sample_count: int
    active: bool
    metrics: dict[str, Any] | None


class RetrainRequest(BaseModel):
    include_live_data: bool = Field(
        default=False,
        description="Include recent LIVE-tagged feature vectors alongside enrollment data for an incremental-style update",
    )


class RetrainResponse(BaseModel):
    model_id: int
    version: int
    algorithm: str
    active: bool
    training_sample_count: int
    metrics: dict[str, Any]


class RollbackResponse(BaseModel):
    rolled_back: bool
    active_version: int | None


class ActivateVersionRequest(BaseModel):
    version: int


class ActivateVersionResponse(BaseModel):
    activated: bool
    active_version: int | None
