"""
Policy Engine.

Maps a `RiskLevel` to a `PolicyAction`, per the spec's POLICY ENGINE table:

    LOW      -> continue silently          -> ALLOW
    MEDIUM   -> log event, more monitoring -> WARN (soft notice)
    HIGH     -> warning + step-up auth     -> STEP_UP
    CRITICAL -> auto-lock, log, evidence   -> LOCK

Implemented as a Strategy (`PolicyStrategy` ABC + `DefaultPolicyStrategy`) so
a different escalation policy (e.g. a stricter lab-exam-mode policy that
locks at HIGH instead of only CRITICAL) can be swapped in without touching
`AuthenticationEngine`. `PolicyEngine` is the Context; it holds a strategy
instance and delegates to it.

Every risk level is ALWAYS logged (an `AuthenticationLog` row is written by
`AuthenticationEngine` regardless of the action) — what varies here is the
*additional* enforcement action layered on top, which is what `PolicyAction`
actually encodes.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from app.db.models.enums import PolicyAction, RiskLevel


class PolicyStrategy(ABC):
    @abstractmethod
    def decide(self, risk_level: RiskLevel) -> PolicyAction:
        raise NotImplementedError


class DefaultPolicyStrategy(PolicyStrategy):
    """The standard escalation ladder described in the spec."""

    _MAPPING: dict[RiskLevel, PolicyAction] = {
        RiskLevel.LOW: PolicyAction.ALLOW,
        RiskLevel.MEDIUM: PolicyAction.WARN,
        RiskLevel.HIGH: PolicyAction.STEP_UP,
        RiskLevel.CRITICAL: PolicyAction.LOCK,
    }

    def decide(self, risk_level: RiskLevel) -> PolicyAction:
        return self._MAPPING[risk_level]


class StrictPolicyStrategy(PolicyStrategy):
    """
    A stricter alternative (e.g. for exam-proctoring mode): escalates to
    LOCK one level earlier than the default. Demonstrates the Strategy
    pattern actually being swappable, not just theoretically pluggable.
    """

    _MAPPING: dict[RiskLevel, PolicyAction] = {
        RiskLevel.LOW: PolicyAction.ALLOW,
        RiskLevel.MEDIUM: PolicyAction.STEP_UP,
        RiskLevel.HIGH: PolicyAction.LOCK,
        RiskLevel.CRITICAL: PolicyAction.LOCK,
    }

    def decide(self, risk_level: RiskLevel) -> PolicyAction:
        return self._MAPPING[risk_level]


class PolicyEngine:
    """Context: delegates the risk-to-action decision to whichever strategy it holds."""

    def __init__(self, strategy: PolicyStrategy | None = None) -> None:
        self.strategy = strategy or DefaultPolicyStrategy()

    def decide(self, risk_level: RiskLevel) -> PolicyAction:
        return self.strategy.decide(risk_level)

    def set_strategy(self, strategy: PolicyStrategy) -> None:
        self.strategy = strategy
