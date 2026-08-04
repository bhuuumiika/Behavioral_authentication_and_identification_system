from __future__ import annotations

from app.db.models.enums import PolicyAction, RiskLevel
from app.services.policy_engine import DefaultPolicyStrategy, PolicyEngine, StrictPolicyStrategy


def test_default_strategy_maps_every_risk_level():
    engine = PolicyEngine()
    assert engine.decide(RiskLevel.LOW) == PolicyAction.ALLOW
    assert engine.decide(RiskLevel.MEDIUM) == PolicyAction.WARN
    assert engine.decide(RiskLevel.HIGH) == PolicyAction.STEP_UP
    assert engine.decide(RiskLevel.CRITICAL) == PolicyAction.LOCK


def test_strict_strategy_escalates_earlier():
    engine = PolicyEngine(strategy=StrictPolicyStrategy())
    assert engine.decide(RiskLevel.MEDIUM) == PolicyAction.STEP_UP
    assert engine.decide(RiskLevel.HIGH) == PolicyAction.LOCK


def test_set_strategy_swaps_behavior_at_runtime():
    engine = PolicyEngine()
    assert engine.decide(RiskLevel.HIGH) == PolicyAction.STEP_UP

    engine.set_strategy(StrictPolicyStrategy())
    assert engine.decide(RiskLevel.HIGH) == PolicyAction.LOCK


def test_default_strategy_is_used_when_none_provided():
    engine = PolicyEngine()
    assert isinstance(engine.strategy, DefaultPolicyStrategy)
