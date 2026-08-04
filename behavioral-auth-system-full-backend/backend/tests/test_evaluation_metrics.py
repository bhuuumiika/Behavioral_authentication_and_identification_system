from __future__ import annotations

import numpy as np
import pytest

from app.evaluation.metrics import (
    aggregate,
    equal_error_rate,
    evaluate_subject,
    far,
    frr,
    roc_auc,
)


def test_far_frr_at_extreme_thresholds():
    genuine = np.array([0.8, 0.9, 0.85, 0.95])
    impostor = np.array([0.1, 0.2, 0.15, 0.05])

    assert far(impostor, threshold=0.0) == 1.0  # everyone accepted
    assert far(impostor, threshold=1.01) == 0.0  # no one accepted
    assert frr(genuine, threshold=0.0) == 0.0  # no one rejected
    assert frr(genuine, threshold=1.01) == 1.0  # everyone rejected


def test_eer_near_zero_for_perfectly_separated_scores():
    genuine = np.array([0.9, 0.95, 0.92, 0.99])
    impostor = np.array([0.05, 0.1, 0.02, 0.08])

    eer, threshold = equal_error_rate(genuine, impostor)
    assert eer < 0.05
    assert 0.08 < threshold < 0.9


def test_eer_near_half_for_identical_distributions():
    rng = np.random.default_rng(0)
    shared = rng.uniform(0.3, 0.7, size=500)
    genuine = shared[:250]
    impostor = shared[250:]

    eer, _ = equal_error_rate(genuine, impostor)
    # Indistinguishable populations should land close to the "coin flip" EER.
    assert 0.3 < eer < 0.7


def test_roc_auc_perfect_separation_is_one():
    genuine = np.array([0.9, 0.95, 1.0])
    impostor = np.array([0.0, 0.05, 0.1])
    assert roc_auc(genuine, impostor) == pytest.approx(1.0)


def test_roc_auc_empty_class_is_nan():
    assert np.isnan(roc_auc(np.array([]), np.array([0.5])))
    assert np.isnan(roc_auc(np.array([0.5]), np.array([])))


def test_evaluate_subject_and_aggregate_shapes():
    genuine = np.array([0.8, 0.85, 0.9])
    impostor = np.array([0.2, 0.15, 0.25])

    m1 = evaluate_subject("alice", genuine, impostor)
    m2 = evaluate_subject("bob", genuine, impostor)
    agg = aggregate([m1, m2])

    assert m1.n_genuine == 3
    assert m1.n_impostor == 3
    assert m1.curve == []  # include_curve defaults to False
    assert set(agg) == {
        "mean_eer",
        "std_eer",
        "mean_roc_auc",
        "std_roc_auc",
        "mean_far_at_reference",
        "mean_frr_at_reference",
    }
    assert agg["mean_eer"] == pytest.approx(m1.eer)  # identical inputs -> identical metrics


def test_aggregate_of_empty_list_is_all_nan():
    agg = aggregate([])
    assert all(np.isnan(v) for v in agg.values())


def test_include_curve_populates_points():
    genuine = np.array([0.8, 0.9])
    impostor = np.array([0.2, 0.3])
    m = evaluate_subject("carol", genuine, impostor, include_curve=True)
    assert len(m.curve) > 0
    assert all(0.0 <= p.threshold <= 1.0 for p in m.curve)
