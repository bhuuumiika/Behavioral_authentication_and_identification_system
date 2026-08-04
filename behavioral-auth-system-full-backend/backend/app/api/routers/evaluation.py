"""
Evaluation Module endpoints — offline benchmarking, not part of the live
authentication path. No `get_db` dependency: everything here operates on a
public-dataset CSV or synthetic data, never on a real enrolled user's data.

Requires `python-multipart` (FastAPI's own requirement for `UploadFile`) —
add it to backend/requirements.txt if it isn't already there.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from app.api.deps import require_internal_api_key
from app.api.schemas_evaluation import (
    AlgorithmListResponse,
    DatasetUploadResponse,
    EvaluationReportResponse,
    FarFrrPointResponse,
    RunEvaluationRequest,
    SubjectMetricsResponse,
)
from app.evaluation.datasets import (
    DatasetSummary,
    SubjectDataset,
    generate_synthetic_dataset,
    load_cmu_keystroke_csv,
)
from app.evaluation.evaluator import EvaluationReport, EvaluationService
from app.ml.registry import available_algorithms

router = APIRouter(
    prefix="/api/evaluation", tags=["evaluation"], dependencies=[Depends(require_internal_api_key)]
)

# In-memory store for uploaded datasets, keyed by a generated dataset_id.
# Deliberately not persisted to the database (see module docstring) — this
# is a research tool whose datasets are, by definition, not real user data,
# and results are meant to be consumed in the same session they were
# produced. Cleared on process restart.
_DATASET_STORE: dict[str, tuple[dict[str, SubjectDataset], DatasetSummary]] = {}


@router.get("/algorithms", response_model=AlgorithmListResponse)
def list_algorithms() -> AlgorithmListResponse:
    return AlgorithmListResponse(algorithms=available_algorithms())


@router.post("/dataset/upload", response_model=DatasetUploadResponse)
async def upload_dataset(file: UploadFile = File(...)) -> DatasetUploadResponse:
    """
    Upload a real benchmark CSV in CMU Keystroke Dynamics Benchmark Dataset
    format (or any dataset sharing its subject/H./DD./UD. column shape,
    e.g. a GREYC keystroke export normalized to the same columns).
    """
    content = await file.read()
    try:
        subject_datasets, summary = load_cmu_keystroke_csv(content)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    dataset_id = str(uuid.uuid4())
    _DATASET_STORE[dataset_id] = (subject_datasets, summary)

    return DatasetUploadResponse(
        dataset_id=dataset_id,
        source=summary.source,
        n_subjects=summary.n_subjects,
        samples_per_subject=summary.samples_per_subject,
        feature_names=list(summary.feature_names),
        warnings=summary.warnings,
    )


@router.post("/run", response_model=EvaluationReportResponse)
def run_evaluation(payload: RunEvaluationRequest) -> EvaluationReportResponse:
    if payload.dataset_id is not None:
        stored = _DATASET_STORE.get(payload.dataset_id)
        if stored is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No uploaded dataset found for dataset_id={payload.dataset_id!r}. "
                "It may have expired (process restart) or was never uploaded.",
            )
        subject_datasets, summary = stored
    else:
        params = payload.synthetic or _default_synthetic_params()
        subject_datasets, summary = generate_synthetic_dataset(
            n_subjects=params.n_subjects,
            samples_per_subject=params.samples_per_subject,
            train_fraction=params.train_fraction,
            impostor_reps_per_subject=params.impostor_reps_per_subject,
            separation=params.separation,
            noise_std=params.noise_std,
            random_state=params.random_state,
        )

    try:
        report = EvaluationService().run(
            subject_datasets, summary, payload.algorithm, include_curves=payload.include_curves
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return _to_response(report)


def _default_synthetic_params():
    from app.api.schemas_evaluation import SyntheticDatasetParams

    return SyntheticDatasetParams()


def _to_response(report: EvaluationReport) -> EvaluationReportResponse:
    return EvaluationReportResponse(
        algorithm=report.algorithm,
        dataset_source=report.dataset_summary.source,
        n_subjects=report.dataset_summary.n_subjects,
        skipped_subjects=report.skipped_subjects,
        aggregate_metrics=report.aggregate_metrics,
        per_subject=[
            SubjectMetricsResponse(
                subject_id=m.subject_id,
                n_genuine=m.n_genuine,
                n_impostor=m.n_impostor,
                eer=m.eer,
                eer_threshold=m.eer_threshold,
                roc_auc=m.roc_auc,
                far_at_reference=m.far_at_reference,
                frr_at_reference=m.frr_at_reference,
                curve=[FarFrrPointResponse(**vars(p)) for p in m.curve],
            )
            for m in report.per_subject
        ],
    )
