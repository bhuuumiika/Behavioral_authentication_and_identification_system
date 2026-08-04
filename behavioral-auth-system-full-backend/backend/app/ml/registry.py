"""
Model registry (Factory pattern).

`ModelManager` never imports `IsolationForestModel` or `StatisticalProfileModel`
directly — it asks this registry for "the model class registered under this
algorithm name". Adding a new algorithm (LSTM, Autoencoder, Deep SVDD, ...)
later means writing one `BaseAnomalyModel` subclass and adding one line here;
nothing else in the codebase changes.
"""
from __future__ import annotations

from app.ml.base import BaseAnomalyModel
from app.ml.isolation_forest_model import IsolationForestModel
from app.ml.statistical_model import StatisticalProfileModel

_REGISTRY: dict[str, type[BaseAnomalyModel]] = {
    IsolationForestModel.algorithm_name: IsolationForestModel,
    StatisticalProfileModel.algorithm_name: StatisticalProfileModel,
}


def register_model(algorithm_name: str, model_cls: type[BaseAnomalyModel]) -> None:
    """Register an additional model implementation (e.g. from a future module)."""
    _REGISTRY[algorithm_name] = model_cls


def create_model(algorithm_name: str, **kwargs) -> BaseAnomalyModel:
    """Factory method: instantiate a fresh, untrained model by algorithm name."""
    try:
        model_cls = _REGISTRY[algorithm_name]
    except KeyError as exc:
        available = ", ".join(sorted(_REGISTRY))
        raise ValueError(
            f"Unknown algorithm '{algorithm_name}'. Available: {available}"
        ) from exc
    return model_cls(**kwargs)


def load_model(algorithm_name: str, path) -> BaseAnomalyModel:
    """Factory method: load a persisted model of the given algorithm from disk."""
    try:
        model_cls = _REGISTRY[algorithm_name]
    except KeyError as exc:
        available = ", ".join(sorted(_REGISTRY))
        raise ValueError(
            f"Unknown algorithm '{algorithm_name}'. Available: {available}"
        ) from exc
    return model_cls.load(path)


def available_algorithms() -> list[str]:
    return sorted(_REGISTRY)
