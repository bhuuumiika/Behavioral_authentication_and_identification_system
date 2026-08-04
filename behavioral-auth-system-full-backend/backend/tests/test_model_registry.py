from __future__ import annotations

import numpy as np
import pytest

from app.ml.base import BaseAnomalyModel
from app.ml.isolation_forest_model import IsolationForestModel
from app.ml.registry import available_algorithms, create_model, load_model, register_model
from app.ml.statistical_model import StatisticalProfileModel


def test_available_algorithms_includes_defaults():
    algos = available_algorithms()
    assert "isolation_forest" in algos
    assert "statistical_profile" in algos


def test_create_model_returns_correct_type():
    assert isinstance(create_model("isolation_forest"), IsolationForestModel)
    assert isinstance(create_model("statistical_profile"), StatisticalProfileModel)


def test_create_model_unknown_algorithm_raises():
    with pytest.raises(ValueError, match="Unknown algorithm"):
        create_model("quantum_flux_capacitor")


def test_load_model_round_trip(tmp_path):
    model = create_model("statistical_profile")
    X = np.random.default_rng(1).normal(size=(20, 3))
    model.fit(X)
    path = tmp_path / "m.joblib"
    model.save(path)

    reloaded = load_model("statistical_profile", path)
    np.testing.assert_allclose(model.score(X[:2]), reloaded.score(X[:2]))


def test_register_model_adds_new_algorithm():
    class DummyModel(BaseAnomalyModel):
        algorithm_name = "dummy"

        def fit(self, X):
            return {}

        def score(self, X):
            return np.ones(X.shape[0])

        def save(self, path):
            pass

        @classmethod
        def load(cls, path):
            return cls()

    register_model("dummy", DummyModel)
    assert "dummy" in available_algorithms()
    assert isinstance(create_model("dummy"), DummyModel)
