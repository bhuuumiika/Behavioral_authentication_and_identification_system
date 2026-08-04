from __future__ import annotations

import numpy as np
import pytest

from app.ml.isolation_forest_model import IsolationForestModel


@pytest.fixture()
def normal_training_data() -> np.ndarray:
    rng = np.random.default_rng(seed=7)
    # Tight cluster simulating one user's consistent behavior across many features.
    return rng.normal(loc=0.0, scale=1.0, size=(200, 6))


def test_fit_returns_training_metrics(normal_training_data):
    model = IsolationForestModel(n_estimators=50, contamination=0.05)
    metrics = model.fit(normal_training_data)
    assert metrics["training_sample_count"] == 200
    assert metrics["feature_count"] == 6
    assert "calibration_low" in metrics and "calibration_high" in metrics


def test_typical_sample_scores_high_confidence(normal_training_data):
    model = IsolationForestModel(n_estimators=100, contamination=0.05)
    model.fit(normal_training_data)

    typical_sample = np.zeros((1, 6))
    confidence = model.score(typical_sample)[0]
    assert 0.0 <= confidence <= 1.0
    assert confidence > 0.5


def test_extreme_outlier_scores_lower_confidence_than_typical(normal_training_data):
    model = IsolationForestModel(n_estimators=100, contamination=0.05)
    model.fit(normal_training_data)

    typical_sample = np.zeros((1, 6))
    outlier_sample = np.full((1, 6), 50.0)  # far outside training distribution

    typical_confidence = model.score(typical_sample)[0]
    outlier_confidence = model.score(outlier_sample)[0]

    assert outlier_confidence < typical_confidence
    assert outlier_confidence <= 0.2


def test_save_and_load_round_trip(tmp_path, normal_training_data):
    model = IsolationForestModel(n_estimators=50, contamination=0.05)
    model.fit(normal_training_data)

    path = tmp_path / "model.joblib"
    model.save(path)
    assert path.exists()

    reloaded = IsolationForestModel.load(path)
    original_scores = model.score(normal_training_data[:5])
    reloaded_scores = reloaded.score(normal_training_data[:5])
    np.testing.assert_allclose(original_scores, reloaded_scores)


def test_scores_always_bounded_in_unit_interval(normal_training_data):
    model = IsolationForestModel(n_estimators=50, contamination=0.05)
    model.fit(normal_training_data)

    rng = np.random.default_rng(seed=99)
    random_samples = rng.uniform(-1000, 1000, size=(50, 6))
    scores = model.score(random_samples)
    assert np.all(scores >= 0.0) and np.all(scores <= 1.0)
