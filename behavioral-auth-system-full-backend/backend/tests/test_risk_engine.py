from __future__ import annotations

import pytest

from app.db.models.enums import Modality, RiskLevel
from app.services.risk_engine import DEFAULT_RISK_THRESHOLDS, RiskEngine


def test_high_confidence_yields_low_risk(db_session):
    engine = RiskEngine(db_session)
    assessment = engine.assess(0.95, {Modality.KEYSTROKE: 0.95})
    assert assessment.risk_level == RiskLevel.LOW


def test_confidence_just_below_medium_threshold_yields_high_risk(db_session):
    engine = RiskEngine(db_session)
    threshold = DEFAULT_RISK_THRESHOLDS["medium"]
    assessment = engine.assess(threshold - 0.01, {Modality.KEYSTROKE: threshold - 0.01})
    assert assessment.risk_level == RiskLevel.HIGH


def test_very_low_confidence_yields_critical_risk(db_session):
    engine = RiskEngine(db_session)
    assessment = engine.assess(0.05, {Modality.KEYSTROKE: 0.05})
    assert assessment.risk_level == RiskLevel.CRITICAL


def test_boundary_values_are_inclusive_on_the_upper_side(db_session):
    engine = RiskEngine(db_session)
    thresholds = engine.get_thresholds()
    assessment = engine.assess(thresholds["high"], {Modality.KEYSTROKE: thresholds["high"]})
    assert assessment.risk_level == RiskLevel.LOW


def test_weakest_modality_identified_correctly(db_session):
    engine = RiskEngine(db_session)
    scores = {Modality.KEYSTROKE: 0.9, Modality.MOUSE: 0.2, Modality.GUI_INTERACTION: 0.7}
    assessment = engine.assess(0.6, scores)
    assert assessment.weakest_modality == Modality.MOUSE
    assert "mouse" in assessment.reason


def test_reason_includes_risk_level_and_confidence(db_session):
    engine = RiskEngine(db_session)
    assessment = engine.assess(0.9, {Modality.KEYSTROKE: 0.9})
    assert "LOW" in assessment.reason
    assert "0.90" in assessment.reason


def test_set_thresholds_persists_and_is_used(db_session):
    engine = RiskEngine(db_session)
    engine.set_thresholds({"low": 0.1, "medium": 0.2, "high": 0.3})
    db_session.commit()

    # 0.25 would be HIGH under defaults but MEDIUM under these custom thresholds.
    assessment = engine.assess(0.25, {Modality.KEYSTROKE: 0.25})
    assert assessment.risk_level == RiskLevel.MEDIUM


def test_set_thresholds_rejects_out_of_order_values(db_session):
    engine = RiskEngine(db_session)
    with pytest.raises(ValueError):
        engine.set_thresholds({"low": 0.8, "medium": 0.5, "high": 0.9})


def test_set_thresholds_rejects_missing_keys(db_session):
    engine = RiskEngine(db_session)
    with pytest.raises(ValueError):
        engine.set_thresholds({"low": 0.1, "medium": 0.5})


def test_assess_with_no_modality_scores_still_returns_risk_level(db_session):
    engine = RiskEngine(db_session)
    assessment = engine.assess(0.5, {})
    assert assessment.weakest_modality is None
    assert assessment.risk_level == RiskLevel.MEDIUM
