from __future__ import annotations

import pytest

from app.db.models.enums import Modality
from app.evaluation.datasets import generate_synthetic_dataset, load_cmu_keystroke_csv
from app.features.pipeline import FeatureExtractionPipeline

KEYSTROKE_FEATURE_NAMES = FeatureExtractionPipeline.feature_names_for(Modality.KEYSTROKE)


def _make_cmu_style_csv(n_subjects: int = 3, reps_per_subject: int = 10) -> str:
    """Builds a minimal but structurally real CMU-format CSV in memory: a 3-key
    password so H./DD./UD. column counts are small and easy to reason about."""
    header = "subject,sessionIndex,rep,H.a,H.b,H.c,DD.a.b,DD.b.c,UD.a.b,UD.b.c"
    rows = [header]
    for s in range(n_subjects):
        base = 0.08 + s * 0.02  # each subject types a bit slower than the last
        for r in range(reps_per_subject):
            jitter = 0.001 * (r % 3)
            rows.append(
                f"s{s:03d},1,{r},"
                f"{base+jitter:.4f},{base+0.01+jitter:.4f},{base+0.02+jitter:.4f},"
                f"{0.15+jitter:.4f},{0.16+jitter:.4f},"
                f"{0.05+jitter:.4f},{0.06+jitter:.4f}"
            )
    return "\n".join(rows)


def test_load_cmu_csv_splits_and_impostor_pool():
    csv_text = _make_cmu_style_csv(n_subjects=4, reps_per_subject=10)
    datasets, summary = load_cmu_keystroke_csv(csv_text, train_fraction=0.6, impostor_reps_per_subject=3)

    assert summary.source == "cmu_keystroke_csv"
    assert summary.n_subjects == 4
    assert set(datasets) == {"s000", "s001", "s002", "s003"}

    s0 = datasets["s000"]
    assert len(s0.train) == 6  # 60% of 10
    assert len(s0.test_genuine) == 4
    # 3 other subjects x 3 impostor reps each
    assert len(s0.test_impostor) == 9
    assert s0.feature_names == KEYSTROKE_FEATURE_NAMES


def test_load_cmu_csv_derived_features_are_plausible():
    csv_text = _make_cmu_style_csv(n_subjects=2, reps_per_subject=5)
    datasets, _ = load_cmu_keystroke_csv(csv_text)
    sample = datasets["s000"].train[0]

    assert sample["keydown_count"] == 3.0  # 3 H.* columns
    assert sample["mean_hold_time"] > 0
    assert sample["mean_digraph_latency"] > 0
    assert sample["mean_flight_time"] > 0
    # Not derivable from this dataset shape — should stay at the documented default.
    assert sample["error_rate"] == 0.0
    assert sample["pause_count"] == 0.0


def test_load_cmu_csv_missing_subject_column_raises():
    bad_csv = "user,H.a\n1,0.1\n"
    with pytest.raises(ValueError, match="subject"):
        load_cmu_keystroke_csv(bad_csv)


def test_load_cmu_csv_no_timing_columns_raises():
    bad_csv = "subject,notes\n1,hello\n"
    with pytest.raises(ValueError, match="timing"):
        load_cmu_keystroke_csv(bad_csv)


def test_synthetic_dataset_shapes():
    datasets, summary = generate_synthetic_dataset(
        n_subjects=5, samples_per_subject=20, train_fraction=0.5, impostor_reps_per_subject=2
    )
    assert summary.source == "synthetic"
    assert summary.n_subjects == 5
    assert len(datasets) == 5

    d = datasets["synthetic_000"]
    assert len(d.train) == 10
    assert len(d.test_genuine) == 10
    assert len(d.test_impostor) == 4 * 2  # 4 other subjects x 2 reps
    assert d.feature_names == KEYSTROKE_FEATURE_NAMES


def test_synthetic_dataset_is_reproducible_with_same_seed():
    d1, _ = generate_synthetic_dataset(n_subjects=3, samples_per_subject=10, random_state=7)
    d2, _ = generate_synthetic_dataset(n_subjects=3, samples_per_subject=10, random_state=7)
    assert d1["synthetic_000"].train == d2["synthetic_000"].train


def test_synthetic_separation_affects_class_spread():
    # Not a strict statistical proof, just a sanity check that the knob does
    # something in the expected direction on average feature magnitude spread.
    close, _ = generate_synthetic_dataset(n_subjects=10, samples_per_subject=10, separation=0.01, random_state=1)
    far_apart, _ = generate_synthetic_dataset(n_subjects=10, samples_per_subject=10, separation=5.0, random_state=1)

    def _mean_pairwise_mean_gap(datasets):
        import numpy as np

        means = [
            np.mean([list(row.values()) for row in d.train], axis=0) for d in datasets.values()
        ]
        means = np.array(means)
        return float(np.std(means))

    assert _mean_pairwise_mean_gap(far_apart) > _mean_pairwise_mean_gap(close)
