"""
Multi-Modal Fusion Engine.

Combines per-modality confidence scores (each already in [0, 1], produced by
`ModelManager.score()`) into one fused confidence for the Risk Engine to act
on. Implements both fusion modes called out in the spec:

- Weighted Average: a configurable per-modality weight, resolvable globally
  or per-user via `SettingsRepository` (falls back to `DEFAULT_FUSION_WEIGHTS`
  if nothing is configured).
- Dynamic Weights: NOT every modality produces a signal on every tick (e.g.
  a user who is only reading, not typing, produces no keystroke events this
  window). Rather than silently treating a missing modality as "confidence
  0" (which would tank fused confidence for someone who simply isn't typing
  right now), this engine renormalizes the configured weights across only
  the modalities that actually reported a score this tick.

"Learned weights in future" (per spec) is supported by construction: nothing
here assumes weights are hand-set. `set_weights()` lets any future component
(e.g. a calibration job that learns per-user weights from labeled data)
persist new weights through the same `SettingsRepository` path used today.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.db.models.enums import Modality
from app.repositories.settings_repository import SettingsRepository

SETTINGS_KEY_FUSION_WEIGHTS = "fusion_weights"

# Sums to 1.0. Keystroke and mouse are weighted highest as the
# highest-fidelity, most continuously available signals; GUI interaction is
# a strong secondary signal; application usage and session context are
# supplementary/contextual and weighted lightly.
DEFAULT_FUSION_WEIGHTS: dict[str, float] = {
    Modality.KEYSTROKE.value: 0.30,
    Modality.MOUSE.value: 0.30,
    Modality.GUI_INTERACTION.value: 0.25,
    Modality.APPLICATION_USAGE.value: 0.10,
    Modality.SESSION_CONTEXT.value: 0.05,
}


@dataclass
class FusionResult:
    fused_confidence: float
    weights_used: dict[Modality, float]
    #: Per-modality share of the fused score (weight * score) — the
    #: EXPLAINABILITY building block for "modality contribution".
    contributions: dict[Modality, float] = field(default_factory=dict)


class FusionEngine:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.settings_repo = SettingsRepository(session)

    def get_weights(self, user_id: int | None = None) -> dict[Modality, float]:
        """Resolve configured weights (user override > global > built-in default)."""
        raw = self.settings_repo.get_value(
            SETTINGS_KEY_FUSION_WEIGHTS, user_id=user_id, default=DEFAULT_FUSION_WEIGHTS
        )
        return {Modality(k): float(v) for k, v in raw.items()}

    def set_weights(self, weights: dict[Modality, float], user_id: int | None = None) -> None:
        total = sum(weights.values())
        if total <= 0:
            raise ValueError("Fusion weights must sum to a positive value.")
        normalized = {modality.value: weight / total for modality, weight in weights.items()}
        self.settings_repo.set_value(SETTINGS_KEY_FUSION_WEIGHTS, normalized, user_id=user_id)

    def fuse(
        self, modality_scores: dict[Modality, float], user_id: int | None = None
    ) -> FusionResult | None:
        """
        Fuse whatever modality confidences are available this tick. Returns
        None if `modality_scores` is empty (no signal at all this tick —
        the caller should not treat that as low confidence, just "no data").
        """
        if not modality_scores:
            return None

        configured_weights = self.get_weights(user_id)

        # Dynamic reweighting: only modalities present this tick participate,
        # renormalized so their weights still sum to 1.
        present_weights = {
            modality: configured_weights.get(modality, 0.0) for modality in modality_scores
        }
        total_weight = sum(present_weights.values())
        if total_weight <= 0:
            # None of the present modalities have a configured weight (e.g. a
            # custom modality with no entry) — fall back to equal weighting.
            present_weights = {modality: 1.0 for modality in modality_scores}
            total_weight = float(len(modality_scores))

        normalized_weights = {m: w / total_weight for m, w in present_weights.items()}

        contributions = {
            modality: normalized_weights[modality] * score
            for modality, score in modality_scores.items()
        }
        fused_confidence = sum(contributions.values())

        return FusionResult(
            fused_confidence=fused_confidence,
            weights_used=normalized_weights,
            contributions=contributions,
        )
