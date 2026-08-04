"""Request/response schemas for the Evaluation Module API (app.api.routers.evaluation).

Kept in its own file rather than added to app.api.schemas: the evaluation
endpoints are an offline research tool with no relationship to the
user/enrollment/auth request shapes already defined there.
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class DatasetUploadResponse(BaseModel):
    dataset_id: str
    source: str
    n_subjects: int
    samples_per_subject: dict[str, int]
    feature_names: list[str]
    warnings: list[str]


class SyntheticDatasetParams(BaseModel):
    n_subjects: int = Field(default=20, ge=2, le=500)
    samples_per_subject: int = Field(default=40, ge=4, le=2000)
    train_fraction: float = Field(default=0.5, gt=0.0, lt=1.0)
    impostor_reps_per_subject: int = Field(default=5, ge=1)
    separation: float = Field(
        default=1.5, gt=0.0, description="Higher = subjects more distinguishable (lower expected EER)."
    )
    noise_std: float = Field(default=1.0, gt=0.0)
    random_state: int = 42


class RunEvaluationRequest(BaseModel):
    algorithm: str = Field(default="isolation_forest")
    dataset_id: str | None = Field(
        default=None, description="From a prior /dataset/upload call. Omit to use synthetic data."
    )
    synthetic: SyntheticDatasetParams | None = Field(
        default=None, description="Used only when dataset_id is omitted."
    )
    include_curves: bool = Field(
        default=False, description="Include the full per-subject FAR/FRR threshold sweep."
    )


class FarFrrPointResponse(BaseModel):
    threshold: float
    far: float
    frr: float


class SubjectMetricsResponse(BaseModel):
    subject_id: str
    n_genuine: int
    n_impostor: int
    eer: float
    eer_threshold: float
    roc_auc: float
    far_at_reference: float
    frr_at_reference: float
    curve: list[FarFrrPointResponse] = []


class EvaluationReportResponse(BaseModel):
    algorithm: str
    dataset_source: str
    n_subjects: int
    skipped_subjects: list[str]
    aggregate_metrics: dict[str, float]
    per_subject: list[SubjectMetricsResponse]


class AlgorithmListResponse(BaseModel):
    algorithms: list[str]
