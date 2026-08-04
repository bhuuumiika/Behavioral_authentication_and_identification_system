"""
Statistical behavioral profile model.

Complements Isolation Forest with a transparent, closed-form model built
from mean/median/variance/std/z-score/confidence-interval statistics per
feature (per the ADDITIONAL STATISTICAL MODELING spec section). Two roles:

1. Cold-start fallback: usable with far fewer samples than Isolation Forest
   needs to be stable, so a brand-new enrollment isn't left with no model at
   all in its first sessions.
2. Ensemble signal: `fusion_engine` (a later module) can combine this
   model's confidence with Isolation Forest's for a more robust decision,
   and this model's per-feature z-scores are directly explainable — useful
   for the EXPLAINABILITY requirement ("modality contribution", "reason for
   decision") in a way raw Isolation Forest internals are not.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from app.ml.base import BaseAnomalyModel

# Floor applied to per-feature std to avoid divide-by-zero for
# constant-valued features (e.g. a feature that's always 0 for this user).
_STD_FLOOR = 1e-6
# Controls how quickly confidence decays with mean absolute z-score.
# confidence = exp(-mean_abs_z / SENSITIVITY); SENSITIVITY=2.0 means a
# mean deviation of ~2 std devs yields ~0.37 confidence.
_SENSITIVITY = 2.0


class StatisticalProfileModel(BaseAnomalyModel):
    algorithm_name = "statistical_profile"

    def __init__(self, sensitivity: float = _SENSITIVITY) -> None:
        self.sensitivity = sensitivity
        self.means: np.ndarray | None = None
        self.stds: np.ndarray | None = None
        self.medians: np.ndarray | None = None
        self.ci_low: np.ndarray | None = None  # 95% CI lower bound per feature
        self.ci_high: np.ndarray | None = None

    def fit(self, X: np.ndarray) -> dict[str, Any]:
        self.means = np.mean(X, axis=0)
        self.medians = np.median(X, axis=0)
        raw_stds = np.std(X, axis=0, ddof=1) if X.shape[0] > 1 else np.zeros(X.shape[1])
        self.stds = np.maximum(raw_stds, _STD_FLOOR)

        # 95% confidence interval of the mean, via the standard error.
        standard_error = self.stds / math.sqrt(max(X.shape[0], 1))
        self.ci_low = self.means - 1.96 * standard_error
        self.ci_high = self.means + 1.96 * standard_error

        return {
            "training_sample_count": int(X.shape[0]),
            "feature_count": int(X.shape[1]),
            "mean_of_means": float(np.mean(self.means)),
            "mean_of_stds": float(np.mean(self.stds)),
        }

    def score(self, X: np.ndarray) -> np.ndarray:
        if self.means is None or self.stds is None:
            raise RuntimeError("StatisticalProfileModel must be fit() before scoring.")
        z_scores = np.abs((X - self.means) / self.stds)
        mean_abs_z = np.mean(z_scores, axis=1)
        confidence = np.exp(-mean_abs_z / self.sensitivity)
        return np.clip(confidence, 0.0, 1.0)

    def per_feature_z_scores(self, x: np.ndarray) -> np.ndarray:
        """Explainability helper: per-feature z-score for a single sample (shape (n_features,))."""
        if self.means is None or self.stds is None:
            raise RuntimeError("StatisticalProfileModel must be fit() before scoring.")
        return (x - self.means) / self.stds

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {
                "sensitivity": self.sensitivity,
                "means": self.means,
                "stds": self.stds,
                "medians": self.medians,
                "ci_low": self.ci_low,
                "ci_high": self.ci_high,
            },
            path,
        )

    @classmethod
    def load(cls, path: Path) -> "StatisticalProfileModel":
        payload = joblib.load(path)
        instance = cls(sensitivity=payload["sensitivity"])
        instance.means = payload["means"]
        instance.stds = payload["stds"]
        instance.medians = payload["medians"]
        instance.ci_low = payload["ci_low"]
        instance.ci_high = payload["ci_high"]
        return instance

    def get_hyperparameters(self) -> dict[str, Any]:
        return {"sensitivity": self.sensitivity}
