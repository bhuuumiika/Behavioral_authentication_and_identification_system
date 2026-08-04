from __future__ import annotations

import numpy as np
import pytest

from app.ml.statistical_model import StatisticalProfileModel


@pytest.fixture()
def training_data() -> np.ndarray:
    rng = np.random.default_rng(seed=3)
    return rng.normal(loc=10.0, scale=2.0, size=(50, 4))


def test_fit_computes_means_and_stds(training_data):
    model = StatisticalProfileModel()
    metrics = model.fit(training_data)
    assert model.means is not None
    assert model.stds is not None
    assert metrics["training_sample_count"] == 50


def test_sample_at_mean_has_high_confidence(training_data):
    model = StatisticalProfileModel()
    model.fit(training_data)

    at_mean = model.means.reshape(1, -1)
    confidence = model.score(at_mean)[0]
    assert confidence > 0.95  # z-scores near zero -> confidence near 1.0


def test_far_outlier_has_low_confidence(training_data):
    model = StatisticalProfileModel(sensitivity=2.0)
    model.fit(training_data)

    outlier = (model.means + 20 * model.stds).reshape(1, -1)
    confidence = model.score(outlier)[0]
    assert confidence < 0.05


def test_confidence_monotonically_decreases_with_deviation(training_data):
    model = StatisticalProfileModel()
    model.fit(training_data)

    near = (model.means + 0.5 * model.stds).reshape(1, -1)
    far = (model.means + 4.0 * model.stds).reshape(1, -1)

    assert model.score(near)[0] > model.score(far)[0]


def test_constant_feature_does_not_divide_by_zero():
    X = np.column_stack([np.full(20, 5.0), np.random.default_rng(1).normal(size=20)])
    model = StatisticalProfileModel()
    model.fit(X)
    # Score a sample matching the constant feature exactly plus a typical value.
    sample = np.array([[5.0, 0.0]])
    confidence = model.score(sample)[0]
    assert 0.0 <= confidence <= 1.0


def test_per_feature_z_scores_explainability(training_data):
    model = StatisticalProfileModel()
    model.fit(training_data)
    sample = (model.means + np.array([0.0, 5.0, 0.0, 0.0])).astype(float)
    z_scores = model.per_feature_z_scores(sample)
    # The perturbed feature (index 1) should have a much larger |z| than the rest.
    assert abs(z_scores[1]) > abs(z_scores[0])
    assert abs(z_scores[1]) > abs(z_scores[2])


def test_save_and_load_round_trip(tmp_path, training_data):
    model = StatisticalProfileModel(sensitivity=1.5)
    model.fit(training_data)

    path = tmp_path / "stat_model.joblib"
    model.save(path)
    reloaded = StatisticalProfileModel.load(path)

    sample = training_data[:3]
    np.testing.assert_allclose(model.score(sample), reloaded.score(sample))
    assert reloaded.sensitivity == 1.5
