"""
Model Manager service.

This is the orchestration layer between the ML algorithms (`app.ml.*`) and
persistence (`ModelRepository` from Module 1). It is the only place that:

- Decides *which* algorithm to train given how much enrollment data exists
  (statistical profile as a cold-start fallback, Isolation Forest once
  enough samples exist — per spec's cold-start-friendly design).
- Converts feature dicts <-> ordered numpy arrays via each modality's
  feature schema (`FeatureExtractionPipeline.feature_names_for`).
- Writes/reads model artifacts to/from `Settings.model_storage_path`.
- Talks to `ModelRepository` for version bookkeeping, activation, rollback.

`AuthenticationEngine` / `IdentificationEngine` (later modules) depend only
on this class's `score()` method — they never touch `app.ml.*` or
`ModelRepository` directly.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models.enums import Modality
from app.features.pipeline import FeatureExtractionPipeline
from app.ml.base import BaseAnomalyModel
from app.ml.registry import create_model, load_model
from app.repositories.model_repository import ModelRepository

# In-memory cache of loaded model artifacts, keyed by file path. Safe to
# cache indefinitely because each trained version gets its own immutable
# file — activation/rollback just repoints which row is "active", it never
# rewrites an existing version's file.
_MODEL_CACHE: dict[str, BaseAnomalyModel] = {}


def _dicts_to_matrix(feature_dicts: list[dict[str, float]], modality: Modality) -> np.ndarray:
    """Convert a list of {feature_name: value} dicts into a stable-column-order matrix."""
    feature_names = FeatureExtractionPipeline.feature_names_for(modality)
    rows = [[d.get(name, 0.0) for name in feature_names] for d in feature_dicts]
    return np.asarray(rows, dtype=np.float64)


class ModelManager:
    """Trains, persists, versions, and scores per-user per-modality anomaly models."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.repo = ModelRepository(session)
        self.settings = get_settings()

    # ------------------------------------------------------------------ #
    # Training
    # ------------------------------------------------------------------ #
    def train(
        self,
        user_id: int,
        modality: Modality,
        feature_dicts: list[dict[str, float]],
        force_algorithm: str | None = None,
        activate: bool = True,
    ) -> dict[str, Any]:
        """
        Train a new model version for (user, modality) from a list of feature
        vector dicts (typically the user's enrollment `FeatureVector.features`
        rows). Returns the persisted `MLModel` row's key fields as a dict.
        """
        if not feature_dicts:
            raise ValueError("Cannot train a model with zero feature vectors.")

        X = _dicts_to_matrix(feature_dicts, modality)

        algorithm = force_algorithm or self._choose_algorithm(sample_count=X.shape[0])
        model = create_model(algorithm)
        metrics = model.fit(X)

        version = self.repo.next_version_number(user_id, modality)
        file_path = self._model_path(user_id, modality, version)
        model.save(file_path)

        record = self.repo.create(
            user_id=user_id,
            modality=modality,
            version=version,
            algorithm=algorithm,
            file_path=str(file_path),
            trained_at=dt.datetime.now(dt.timezone.utc),
            training_sample_count=X.shape[0],
            metrics=metrics,
            hyperparameters=model.get_hyperparameters(),
            active=False,
        )

        if activate:
            self.repo.activate(record.id)

        _MODEL_CACHE[str(file_path)] = model

        return {
            "model_id": record.id,
            "version": record.version,
            "algorithm": record.algorithm,
            "metrics": metrics,
            "active": activate,
        }

    def _choose_algorithm(self, sample_count: int) -> str:
        """
        Cold-start-aware algorithm selection: Isolation Forest needs a
        reasonable sample count to produce a stable forest; below that
        threshold, fall back to the statistical profile model so a user
        isn't left without any model at all after their first session.
        """
        if sample_count >= self.settings.min_enrollment_samples_isolation_forest:
            return "isolation_forest"
        return "statistical_profile"

    # ------------------------------------------------------------------ #
    # Scoring
    # ------------------------------------------------------------------ #
    def score(
        self, user_id: int, modality: Modality, feature_dict: dict[str, float]
    ) -> float | None:
        """
        Return the active model's confidence in [0, 1] for one feature
        vector, or None if the user has no active model for this modality
        yet (e.g. enrollment incomplete).
        """
        active_record = self.repo.get_active(user_id, modality)
        if active_record is None:
            return None

        model = self._load_cached(active_record.algorithm, Path(active_record.file_path))
        X = _dicts_to_matrix([feature_dict], modality)
        return float(model.score(X)[0])

    def explain(
        self, user_id: int, modality: Modality, feature_dict: dict[str, float]
    ) -> dict[str, float] | None:
        """
        Per-feature deviation explanation, when the active model supports it
        (currently: StatisticalProfileModel). Returns {feature_name: z_score}
        or None if unsupported/no active model — used by the (later) Risk
        Engine to explain *why* confidence dropped.
        """
        active_record = self.repo.get_active(user_id, modality)
        if active_record is None:
            return None

        model = self._load_cached(active_record.algorithm, Path(active_record.file_path))
        if not hasattr(model, "per_feature_z_scores"):
            return None

        feature_names = FeatureExtractionPipeline.feature_names_for(modality)
        x = np.asarray([feature_dict.get(name, 0.0) for name in feature_names], dtype=np.float64)
        z_scores = model.per_feature_z_scores(x)  # type: ignore[attr-defined]
        return dict(zip(feature_names, z_scores.tolist()))

    # ------------------------------------------------------------------ #
    # Versioning / lifecycle
    # ------------------------------------------------------------------ #
    def rollback(self, user_id: int, modality: Modality) -> bool:
        """Roll back to the previous model version. Returns False if no earlier version exists."""
        result = self.repo.rollback_to_previous(user_id, modality)
        return result is not None

    def activate_version(self, user_id: int, modality: Modality, version: int) -> bool:
        """Explicitly activate a specific historical version (the RESTORE operation). Returns False if not found."""
        for record in self.repo.list_versions(user_id, modality):
            if record.version == version:
                self.repo.activate(record.id)
                return True
        return False

    def list_versions(self, user_id: int, modality: Modality) -> list[dict[str, Any]]:
        return [
            {
                "id": m.id,
                "version": m.version,
                "algorithm": m.algorithm,
                "trained_at": m.trained_at,
                "training_sample_count": m.training_sample_count,
                "active": m.active,
                "metrics": m.metrics,
            }
            for m in self.repo.list_versions(user_id, modality)
        ]

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #
    def _model_path(self, user_id: int, modality: Modality, version: int) -> Path:
        user_dir = self.settings.model_storage_path / str(user_id)
        return user_dir / f"{modality.value}_v{version}.joblib"

    def _load_cached(self, algorithm: str, path: Path) -> BaseAnomalyModel:
        key = str(path)
        if key not in _MODEL_CACHE:
            _MODEL_CACHE[key] = load_model(algorithm, path)
        return _MODEL_CACHE[key]
