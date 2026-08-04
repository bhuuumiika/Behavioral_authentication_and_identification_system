"""
Anomaly model abstraction.

Every "is this behavior consistent with the enrolled user?" model — whether
today's Isolation Forest or a future LSTM/Autoencoder/Siamese network —
implements this interface. `ModelManager` (the Context) only ever talks to
`BaseAnomalyModel`, never to a concrete algorithm, so new algorithms can be
added by (1) implementing this interface and (2) registering it in
`registry.py` — zero changes to `ModelManager`, `AuthenticationEngine`, or
`IdentificationEngine`.

Confidence contract: `score()` must return values in [0, 1], where 1.0 means
"perfectly consistent with the enrolled profile" and 0.0 means "maximally
anomalous". This normalization is each model's own responsibility (raw
Isolation Forest decision function scores, autoencoder reconstruction error,
etc. all have different native ranges) — the rest of the system only ever
reasons about the normalized [0, 1] confidence.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import numpy as np


class BaseAnomalyModel(ABC):
    """Strategy interface for per-user, per-modality anomaly/consistency scoring."""

    #: Short machine-readable name stored in `MLModel.algorithm` and used by
    #: the model registry's Factory lookup.
    algorithm_name: str = "base"

    @abstractmethod
    def fit(self, X: np.ndarray) -> dict[str, Any]:
        """
        Train on a matrix of shape (n_samples, n_features) drawn from the
        enrolled user's behavior. Returns a metrics dict (e.g. training
        sample count, internal calibration stats) to be persisted alongside
        the model version.
        """
        raise NotImplementedError

    @abstractmethod
    def score(self, X: np.ndarray) -> np.ndarray:
        """Return an array of shape (n_samples,) of confidence values in [0, 1]."""
        raise NotImplementedError

    @abstractmethod
    def save(self, path: Path) -> None:
        raise NotImplementedError

    @classmethod
    @abstractmethod
    def load(cls, path: Path) -> "BaseAnomalyModel":
        raise NotImplementedError

    def get_hyperparameters(self) -> dict[str, Any]:
        """Override to expose hyperparameters for persistence/explainability."""
        return {}
