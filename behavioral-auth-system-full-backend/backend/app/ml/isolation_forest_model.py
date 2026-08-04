"""
Isolation Forest based anomaly model — the system's primary model per spec.

Wraps `sklearn.pipeline.Pipeline(StandardScaler, IsolationForest)` so
feature scaling travels with the model artifact (no separate scaler to lose
track of). `IsolationForest.decision_function()` returns higher-is-more-normal
scores with no fixed range, so at fit time we calibrate against the
5th/95th percentile of the *training* decision scores and linearly map any
future score into [0, 1] confidence, clipping outside that range.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.core.config import get_settings
from app.ml.base import BaseAnomalyModel


class IsolationForestModel(BaseAnomalyModel):
    algorithm_name = "isolation_forest"

    def __init__(
        self,
        n_estimators: int | None = None,
        contamination: float | None = None,
        random_state: int = 42,
    ) -> None:
        settings = get_settings()
        self.n_estimators = n_estimators or settings.isolation_forest_n_estimators
        self.contamination = contamination or settings.isolation_forest_contamination
        self.random_state = random_state

        self.pipeline: Pipeline = Pipeline(
            steps=[
                ("scaler", StandardScaler()),
                (
                    "isolation_forest",
                    IsolationForest(
                        n_estimators=self.n_estimators,
                        contamination=self.contamination,
                        random_state=self.random_state,
                    ),
                ),
            ]
        )
        # Calibration bounds set during fit(); used to map decision_function
        # output into a [0, 1] confidence range.
        self._calib_low: float = -1.0
        self._calib_high: float = 1.0

    def fit(self, X: np.ndarray) -> dict[str, Any]:
        self.pipeline.fit(X)
        raw_scores = self.pipeline.decision_function(X)
        self._calib_low = float(np.percentile(raw_scores, 5))
        self._calib_high = float(np.percentile(raw_scores, 95))
        if self._calib_high <= self._calib_low:
            # Degenerate case (near-identical training samples): widen the
            # band slightly so scoring doesn't divide by ~zero.
            self._calib_high = self._calib_low + 1e-6

        return {
            "training_sample_count": int(X.shape[0]),
            "feature_count": int(X.shape[1]),
            "calibration_low": self._calib_low,
            "calibration_high": self._calib_high,
            "mean_training_score": float(np.mean(raw_scores)),
            "std_training_score": float(np.std(raw_scores)),
        }

    def score(self, X: np.ndarray) -> np.ndarray:
        raw_scores = self.pipeline.decision_function(X)
        normalized = (raw_scores - self._calib_low) / (self._calib_high - self._calib_low)
        return np.clip(normalized, 0.0, 1.0)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {
                "pipeline": self.pipeline,
                "calib_low": self._calib_low,
                "calib_high": self._calib_high,
                "n_estimators": self.n_estimators,
                "contamination": self.contamination,
                "random_state": self.random_state,
            },
            path,
        )

    @classmethod
    def load(cls, path: Path) -> "IsolationForestModel":
        payload = joblib.load(path)
        instance = cls(
            n_estimators=payload["n_estimators"],
            contamination=payload["contamination"],
            random_state=payload["random_state"],
        )
        instance.pipeline = payload["pipeline"]
        instance._calib_low = payload["calib_low"]
        instance._calib_high = payload["calib_high"]
        return instance

    def get_hyperparameters(self) -> dict[str, Any]:
        return {
            "n_estimators": self.n_estimators,
            "contamination": self.contamination,
            "random_state": self.random_state,
        }
