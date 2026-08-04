from __future__ import annotations

import pytest

from app.evaluation.datasets import generate_synthetic_dataset
from app.evaluation.evaluator import EvaluationService


@pytest.mark.parametrize("algorithm", ["isolation_forest", "statistical_profile"])
def test_evaluator_runs_end_to_end_with_real_models(algorithm):
    datasets, summary = generate_synthetic_dataset(
        n_subjects=6, samples_per_subject=40, separation=4.0, noise_std=0.5, random_state=1
    )
    report = EvaluationService().run(datasets, summary, algorithm)

    assert report.algorithm == algorithm
    assert len(report.per_subject) == 6
    assert report.skipped_subjects == []
    # Well-separated synthetic subjects should be clearly distinguishable.
    assert report.aggregate_metrics["mean_eer"] < 0.35
    assert report.aggregate_metrics["mean_roc_auc"] > 0.6


def test_evaluator_harder_separation_yields_worse_eer_than_easy_separation():
    easy, easy_summary = generate_synthetic_dataset(
        n_subjects=6, samples_per_subject=40, separation=5.0, noise_std=0.3, random_state=2
    )
    hard, hard_summary = generate_synthetic_dataset(
        n_subjects=6, samples_per_subject=40, separation=0.05, noise_std=1.0, random_state=2
    )

    service = EvaluationService()
    easy_report = service.run(easy, easy_summary, "isolation_forest")
    hard_report = service.run(hard, hard_summary, "isolation_forest")

    assert easy_report.aggregate_metrics["mean_eer"] < hard_report.aggregate_metrics["mean_eer"]


def test_evaluator_unknown_algorithm_raises():
    datasets, summary = generate_synthetic_dataset(n_subjects=3, samples_per_subject=10)
    with pytest.raises(ValueError, match="Unknown algorithm"):
        EvaluationService().run(datasets, summary, "not_a_real_algorithm")


def test_evaluator_skips_subject_with_no_training_data():
    datasets, summary = generate_synthetic_dataset(n_subjects=3, samples_per_subject=10)
    datasets["synthetic_000"].train = []

    report = EvaluationService().run(datasets, summary, "statistical_profile")
    assert "synthetic_000" in report.skipped_subjects
    assert len(report.per_subject) == 2


def test_evaluator_include_curves_flag_propagates():
    datasets, summary = generate_synthetic_dataset(n_subjects=2, samples_per_subject=10)
    report = EvaluationService().run(datasets, summary, "statistical_profile", include_curves=True)
    assert all(len(m.curve) > 0 for m in report.per_subject)
