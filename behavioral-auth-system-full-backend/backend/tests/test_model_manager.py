from __future__ import annotations

import numpy as np
import pytest

from app.core.config import get_settings
from app.db.models.enums import Modality
from app.features.pipeline import FeatureExtractionPipeline
from app.ml.model_manager import ModelManager, _MODEL_CACHE
from app.repositories.user_repository import UserRepository


@pytest.fixture(autouse=True)
def _isolated_model_storage(tmp_path, monkeypatch):
    """Point model storage at a per-test temp dir and clear the settings/model caches."""
    monkeypatch.setenv("BBA_MODEL_STORAGE_DIR", str(tmp_path / "models"))
    get_settings.cache_clear()
    _MODEL_CACHE.clear()
    yield
    get_settings.cache_clear()
    _MODEL_CACHE.clear()


def _make_user(db_session):
    return UserRepository(db_session).create(username="model_manager_user")


def _feature_dicts(n: int, seed: int = 0) -> list[dict[str, float]]:
    rng = np.random.default_rng(seed)
    names = FeatureExtractionPipeline.feature_names_for(Modality.KEYSTROKE)
    return [
        {name: float(v) for name, v in zip(names, rng.normal(loc=0.0, scale=1.0, size=len(names)))}
        for _ in range(n)
    ]


def test_train_below_threshold_uses_statistical_profile(db_session):
    user = _make_user(db_session)
    db_session.commit()
    manager = ModelManager(db_session)

    result = manager.train(user.id, Modality.KEYSTROKE, _feature_dicts(5))
    db_session.commit()

    assert result["algorithm"] == "statistical_profile"
    assert result["active"] is True


def test_train_above_threshold_uses_isolation_forest(db_session):
    user = _make_user(db_session)
    db_session.commit()
    manager = ModelManager(db_session)

    # Above default min_enrollment_samples_isolation_forest (30)
    result = manager.train(user.id, Modality.KEYSTROKE, _feature_dicts(40))
    db_session.commit()

    assert result["algorithm"] == "isolation_forest"


def test_score_returns_none_when_no_active_model(db_session):
    user = _make_user(db_session)
    db_session.commit()
    manager = ModelManager(db_session)

    confidence = manager.score(user.id, Modality.KEYSTROKE, _feature_dicts(1)[0])
    assert confidence is None


def test_score_after_training_returns_bounded_confidence(db_session):
    user = _make_user(db_session)
    db_session.commit()
    manager = ModelManager(db_session)

    manager.train(user.id, Modality.KEYSTROKE, _feature_dicts(40))
    db_session.commit()

    confidence = manager.score(user.id, Modality.KEYSTROKE, _feature_dicts(1, seed=1)[0])
    assert confidence is not None
    assert 0.0 <= confidence <= 1.0


def test_retraining_creates_new_version_and_activates_it(db_session):
    user = _make_user(db_session)
    db_session.commit()
    manager = ModelManager(db_session)

    first = manager.train(user.id, Modality.KEYSTROKE, _feature_dicts(35))
    db_session.commit()
    second = manager.train(user.id, Modality.KEYSTROKE, _feature_dicts(35, seed=5))
    db_session.commit()

    assert second["version"] == first["version"] + 1
    versions = manager.list_versions(user.id, Modality.KEYSTROKE)
    active_versions = [v for v in versions if v["active"]]
    assert len(active_versions) == 1
    assert active_versions[0]["version"] == second["version"]


def test_rollback_reactivates_previous_version(db_session):
    user = _make_user(db_session)
    db_session.commit()
    manager = ModelManager(db_session)

    manager.train(user.id, Modality.KEYSTROKE, _feature_dicts(35))
    db_session.commit()
    manager.train(user.id, Modality.KEYSTROKE, _feature_dicts(35, seed=5))
    db_session.commit()

    rolled_back = manager.rollback(user.id, Modality.KEYSTROKE)
    db_session.commit()
    assert rolled_back is True

    versions = manager.list_versions(user.id, Modality.KEYSTROKE)
    active = [v for v in versions if v["active"]][0]
    assert active["version"] == 1


def test_explain_returns_per_feature_z_scores_for_statistical_model(db_session):
    user = _make_user(db_session)
    db_session.commit()
    manager = ModelManager(db_session)

    manager.train(user.id, Modality.KEYSTROKE, _feature_dicts(5))  # statistical_profile
    db_session.commit()

    explanation = manager.explain(user.id, Modality.KEYSTROKE, _feature_dicts(1, seed=2)[0])
    assert explanation is not None
    feature_names = FeatureExtractionPipeline.feature_names_for(Modality.KEYSTROKE)
    assert set(explanation.keys()) == set(feature_names)


def test_train_with_no_feature_dicts_raises(db_session):
    user = _make_user(db_session)
    db_session.commit()
    manager = ModelManager(db_session)

    with pytest.raises(ValueError):
        manager.train(user.id, Modality.KEYSTROKE, [])
