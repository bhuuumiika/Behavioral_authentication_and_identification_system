"""
Risk Engine.

Converts a fused confidence score (from `FusionEngine`) into one of four
risk levels, with an explanation identifying which modality contributed
least to the score — the EXPLAINABILITY requirement's "reason for decision"
and "modality contribution" satisfied in one pass, since fusion contributions
and risk explanation are inherently the same computation viewed from two
angles.

Thresholds are configurable (SETTINGS requirement: "Thresholds"), resolved
per-user-or-global through `SettingsRepository` exactly like fusion weights,
falling back to `DEFAULT_RISK_THRESHOLDS` if nothing is configured.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.db.models.enums import Modality, RiskLevel
from app.repositories.settings_repository import SettingsRepository

SETTINGS_KEY_RISK_THRESHOLDS = "risk_thresholds"

# Confidence >= high -> LOW risk; >= medium -> MEDIUM; >= low -> HIGH; below -> CRITICAL.
DEFAULT_RISK_THRESHOLDS: dict[str, float] = {
    "low": 0.25,
    "medium": 0.50,
    "high": 0.75,
}


@dataclass
class RiskAssessment:
    risk_level: RiskLevel
    fused_confidence: float
    weakest_modality: Modality | None
    reason: str


class RiskEngine:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.settings_repo = SettingsRepository(session)

    def get_thresholds(self, user_id: int | None = None) -> dict[str, float]:
        return self.settings_repo.get_value(
            SETTINGS_KEY_RISK_THRESHOLDS, user_id=user_id, default=DEFAULT_RISK_THRESHOLDS
        )

    def set_thresholds(self, thresholds: dict[str, float], user_id: int | None = None) -> None:
        required_keys = {"low", "medium", "high"}
        if not required_keys.issubset(thresholds):
            raise ValueError(f"Thresholds must include keys: {sorted(required_keys)}")
        if not (thresholds["low"] < thresholds["medium"] < thresholds["high"]):
            raise ValueError("Thresholds must satisfy low < medium < high.")
        self.settings_repo.set_value(SETTINGS_KEY_RISK_THRESHOLDS, thresholds, user_id=user_id)

    def assess(
        self,
        fused_confidence: float,
        modality_scores: dict[Modality, float],
        user_id: int | None = None,
    ) -> RiskAssessment:
        thresholds = self.get_thresholds(user_id)

        if fused_confidence >= thresholds["high"]:
            risk_level = RiskLevel.LOW
        elif fused_confidence >= thresholds["medium"]:
            risk_level = RiskLevel.MEDIUM
        elif fused_confidence >= thresholds["low"]:
            risk_level = RiskLevel.HIGH
        else:
            risk_level = RiskLevel.CRITICAL

        weakest_modality, weakest_score = self._weakest_modality(modality_scores)
        reason = self._build_reason(risk_level, fused_confidence, weakest_modality, weakest_score)

        return RiskAssessment(
            risk_level=risk_level,
            fused_confidence=fused_confidence,
            weakest_modality=weakest_modality,
            reason=reason,
        )

    @staticmethod
    def _weakest_modality(
        modality_scores: dict[Modality, float],
    ) -> tuple[Modality | None, float | None]:
        if not modality_scores:
            return None, None
        weakest = min(modality_scores.items(), key=lambda item: item[1])
        return weakest

    @staticmethod
    def _build_reason(
        risk_level: RiskLevel,
        fused_confidence: float,
        weakest_modality: Modality | None,
        weakest_score: float | None,
    ) -> str:
        base = f"Fused confidence {fused_confidence:.2f} classified as {risk_level.value.upper()} risk."
        if weakest_modality is None:
            return base
        return (
            f"{base} Weakest signal: {weakest_modality.value} "
            f"(confidence {weakest_score:.2f})."
        )
