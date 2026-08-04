from __future__ import annotations

import pytest

from app.db.models.enums import Modality
from app.repositories.user_repository import UserRepository
from app.services.fusion_engine import DEFAULT_FUSION_WEIGHTS, FusionEngine


def _make_user(db_session):
    return UserRepository(db_session).create(username="fusion_user")


def test_fuse_returns_none_for_empty_scores(db_session):
    engine = FusionEngine(db_session)
    assert engine.fuse({}) is None


def test_fuse_uses_default_weights_when_all_modalities_present(db_session):
    engine = FusionEngine(db_session)
    scores = {
        Modality.KEYSTROKE: 0.9,
        Modality.MOUSE: 0.9,
        Modality.GUI_INTERACTION: 0.9,
        Modality.APPLICATION_USAGE: 0.9,
        Modality.SESSION_CONTEXT: 0.9,
    }
    result = engine.fuse(scores)
    assert abs(result.fused_confidence - 0.9) < 1e-9


def test_fuse_renormalizes_weights_when_modality_missing(db_session):
    engine = FusionEngine(db_session)
    # Only keystroke and mouse present -> their weights (0.3, 0.3) should
    # renormalize to (0.5, 0.5) rather than treating missing modalities as 0.
    scores = {Modality.KEYSTROKE: 1.0, Modality.MOUSE: 0.0}
    result = engine.fuse(scores)
    assert abs(result.fused_confidence - 0.5) < 1e-9


def test_fuse_contributions_sum_to_fused_confidence(db_session):
    engine = FusionEngine(db_session)
    scores = {Modality.KEYSTROKE: 0.8, Modality.MOUSE: 0.4, Modality.GUI_INTERACTION: 0.6}
    result = engine.fuse(scores)
    assert abs(sum(result.contributions.values()) - result.fused_confidence) < 1e-9


def test_get_weights_falls_back_to_default(db_session):
    engine = FusionEngine(db_session)
    weights = engine.get_weights()
    assert weights[Modality.KEYSTROKE] == DEFAULT_FUSION_WEIGHTS[Modality.KEYSTROKE.value]


def test_set_weights_normalizes_and_persists(db_session):
    engine = FusionEngine(db_session)
    engine.set_weights({Modality.KEYSTROKE: 2.0, Modality.MOUSE: 2.0})
    db_session.commit()

    weights = engine.get_weights()
    assert abs(weights[Modality.KEYSTROKE] - 0.5) < 1e-9
    assert abs(weights[Modality.MOUSE] - 0.5) < 1e-9


def test_set_weights_rejects_non_positive_total(db_session):
    engine = FusionEngine(db_session)
    with pytest.raises(ValueError):
        engine.set_weights({Modality.KEYSTROKE: 0.0, Modality.MOUSE: 0.0})


def test_user_scoped_weights_override_global(db_session):
    user = _make_user(db_session)
    db_session.commit()
    engine = FusionEngine(db_session)

    engine.set_weights({Modality.KEYSTROKE: 1.0, Modality.MOUSE: 0.0}, user_id=user.id)
    db_session.commit()

    user_weights = engine.get_weights(user_id=user.id)
    global_weights = engine.get_weights()
    assert user_weights[Modality.KEYSTROKE] == 1.0
    assert global_weights[Modality.KEYSTROKE] != 1.0
