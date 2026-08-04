"""
Evaluation service.

Deliberately reuses the production ML layer as-is: `app.ml.registry.create_model`
and `BaseAnomalyModel.fit`/`.score` — the exact same interface `ModelManager`
(Module 2) drives in production. This module never reimplements Isolation
Forest or the statistical model; it only supplies a different data source
(a public benchmark or synthetic data instead of a live user's enrollment
vectors) and different bookkeeping (per-subject FAR/FRR/EER/ROC-AUC instead
of a single trained artifact). That's the whole point of an offline
benchmark: validate the *actual* model code, not a stand-in for it.

This module has no database dependency — evaluation runs are ephemeral and
don't touch `ModelRepository` or any other Module 1 table. Results are
returned directly to the caller (the API layer may cache them in-memory for
a request/response round trip, see app.api.routers.evaluation).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.evaluation.datasets import DatasetSummary, SubjectDataset
from app.evaluation.metrics import SubjectMetrics, aggregate, evaluate_subject
from app.ml.registry import available_algorithms, create_model


@dataclass
class EvaluationReport:
    algorithm: str
    dataset_summary: DatasetSummary
    per_subject: list[SubjectMetrics]
    aggregate_metrics: dict[str, float]
    skipped_subjects: list[str] = field(default_factory=list)


class EvaluationService:
    """Runs a full train-per-subject / score-held-out-splits benchmark."""

    def run(
        self,
        subject_datasets: dict[str, SubjectDataset],
        dataset_summary: DatasetSummary,
        algorithm: str,
        include_curves: bool = False,
    ) -> EvaluationReport:
        if algorithm not in available_algorithms():
            raise ValueError(
                f"Unknown algorithm '{algorithm}'. Available: {', '.join(available_algorithms())}"
            )

        per_subject: list[SubjectMetrics] = []
        skipped: list[str] = []

        for subject_id, dataset in subject_datasets.items():
            if not dataset.train:
                skipped.append(subject_id)
                continue

            model = create_model(algorithm)
            X_train = dataset.to_matrix(dataset.train)
            model.fit(X_train)

            genuine_scores = (
                model.score(dataset.to_matrix(dataset.test_genuine))
                if dataset.test_genuine
                else _empty()
            )
            impostor_scores = (
                model.score(dataset.to_matrix(dataset.test_impostor))
                if dataset.test_impostor
                else _empty()
            )

            per_subject.append(
                evaluate_subject(
                    subject_id, genuine_scores, impostor_scores, include_curve=include_curves
                )
            )

        return EvaluationReport(
            algorithm=algorithm,
            dataset_summary=dataset_summary,
            per_subject=per_subject,
            aggregate_metrics=aggregate(per_subject),
            skipped_subjects=skipped,
        )


def _empty():
    import numpy as np

    return np.array([], dtype=np.float64)
