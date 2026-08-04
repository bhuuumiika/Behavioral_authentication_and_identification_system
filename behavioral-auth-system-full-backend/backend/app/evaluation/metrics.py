"""
Biometric verification metrics.

Standard evaluation for a one-class "is this the enrolled user?" model:
given a held-out set of GENUINE scores (the enrolled user's own behavior,
never seen during fit) and IMPOSTOR scores (other subjects' behavior scored
against that same model), compute the metrics the literature reports for
keystroke/mouse dynamics systems (Killourhy & Maxion 2009 and successors):

- FAR(t)  False Accept Rate at threshold t  = P(impostor score >= t)
- FRR(t)  False Reject Rate at threshold t  = P(genuine score  <  t)
- EER     Equal Error Rate, the point on the FAR/FRR curve where the two
          cross (or are closest, if the curve doesn't cross exactly at a
          sampled threshold) — the single most commonly reported number for
          this class of system.
- ROC-AUC Area under the ROC curve, genuine=1 / impostor=0.

`BaseAnomalyModel.score()` (see app.ml.base) is documented to return
confidence in [0, 1] where 1.0 = "consistent with enrolled profile" — higher
is more genuine. Everything here assumes that convention.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from sklearn.metrics import roc_auc_score, roc_curve

# Threshold grid used to trace the FAR/FRR curve and locate the EER when no
# exact crossing exists at a sampled point.
_DEFAULT_THRESHOLD_STEPS = 201
# Reported alongside the EER for interpretability: the FAR/FRR at a fixed,
# literature-typical operating point.
_REFERENCE_THRESHOLD = 0.5


@dataclass(frozen=True)
class FarFrrPoint:
    threshold: float
    far: float
    frr: float


@dataclass(frozen=True)
class SubjectMetrics:
    """Result of evaluating one subject's held-out genuine/impostor scores."""

    subject_id: str
    n_genuine: int
    n_impostor: int
    eer: float
    eer_threshold: float
    roc_auc: float
    far_at_reference: float
    frr_at_reference: float
    curve: list[FarFrrPoint] = field(default_factory=list)


def far(impostor_scores: np.ndarray, threshold: float) -> float:
    """Fraction of impostor scores accepted (score >= threshold)."""
    if impostor_scores.size == 0:
        return float("nan")
    return float(np.mean(impostor_scores >= threshold))


def frr(genuine_scores: np.ndarray, threshold: float) -> float:
    """Fraction of genuine scores rejected (score < threshold)."""
    if genuine_scores.size == 0:
        return float("nan")
    return float(np.mean(genuine_scores < threshold))


def far_frr_curve(
    genuine_scores: np.ndarray,
    impostor_scores: np.ndarray,
    n_steps: int = _DEFAULT_THRESHOLD_STEPS,
) -> list[FarFrrPoint]:
    thresholds = np.linspace(0.0, 1.0, n_steps)
    return [
        FarFrrPoint(
            threshold=float(t),
            far=far(impostor_scores, t),
            frr=frr(genuine_scores, t),
        )
        for t in thresholds
    ]


def equal_error_rate(
    genuine_scores: np.ndarray,
    impostor_scores: np.ndarray,
    n_steps: int = _DEFAULT_THRESHOLD_STEPS,
) -> tuple[float, float]:
    """
    Returns (eer, threshold). EER is taken at the threshold where |FAR - FRR|
    is smallest across the sampled grid, linearly interpolating between the
    two closest sampled thresholds that bracket a sign change for a more
    precise estimate when one exists.
    """
    curve = far_frr_curve(genuine_scores, impostor_scores, n_steps)
    diffs = np.array([p.far - p.frr for p in curve])

    sign_changes = np.where(np.diff(np.sign(diffs)) != 0)[0]
    if sign_changes.size > 0:
        i = int(sign_changes[0])
        p1, p2 = curve[i], curve[i + 1]
        d1, d2 = diffs[i], diffs[i + 1]
        # Linear interpolation for the crossing point.
        if d2 != d1:
            frac = d1 / (d1 - d2)
        else:
            frac = 0.0
        threshold = p1.threshold + frac * (p2.threshold - p1.threshold)
        far_val = p1.far + frac * (p2.far - p1.far)
        frr_val = p1.frr + frac * (p2.frr - p1.frr)
        eer = float((far_val + frr_val) / 2.0)
        return eer, float(threshold)

    # No crossing in range (small-sample or degenerate case): report the
    # closest point on the grid instead of failing.
    best_idx = int(np.argmin(np.abs(diffs)))
    best = curve[best_idx]
    return float((best.far + best.frr) / 2.0), best.threshold


def roc_auc(genuine_scores: np.ndarray, impostor_scores: np.ndarray) -> float:
    """ROC-AUC with genuine=1, impostor=0. NaN if either class is empty or
    a class has only one unique score (sklearn can't define a curve)."""
    if genuine_scores.size == 0 or impostor_scores.size == 0:
        return float("nan")
    y_true = np.concatenate([np.ones_like(genuine_scores), np.zeros_like(impostor_scores)])
    y_score = np.concatenate([genuine_scores, impostor_scores])
    try:
        return float(roc_auc_score(y_true, y_score))
    except ValueError:
        return float("nan")


def evaluate_subject(
    subject_id: str,
    genuine_scores: np.ndarray,
    impostor_scores: np.ndarray,
    include_curve: bool = False,
) -> SubjectMetrics:
    eer, eer_threshold = equal_error_rate(genuine_scores, impostor_scores)
    return SubjectMetrics(
        subject_id=subject_id,
        n_genuine=int(genuine_scores.size),
        n_impostor=int(impostor_scores.size),
        eer=eer,
        eer_threshold=eer_threshold,
        roc_auc=roc_auc(genuine_scores, impostor_scores),
        far_at_reference=far(impostor_scores, _REFERENCE_THRESHOLD),
        frr_at_reference=frr(genuine_scores, _REFERENCE_THRESHOLD),
        curve=far_frr_curve(genuine_scores, impostor_scores) if include_curve else [],
    )


def aggregate(per_subject: list[SubjectMetrics]) -> dict[str, float]:
    """Macro-average across subjects — the standard way this literature
    reports a single system-level number (each subject counts equally,
    regardless of how many samples they contributed)."""
    if not per_subject:
        return {
            "mean_eer": float("nan"),
            "std_eer": float("nan"),
            "mean_roc_auc": float("nan"),
            "std_roc_auc": float("nan"),
            "mean_far_at_reference": float("nan"),
            "mean_frr_at_reference": float("nan"),
        }

    def _clean(values: list[float]) -> np.ndarray:
        arr = np.array(values, dtype=np.float64)
        return arr[~np.isnan(arr)]

    eers = _clean([m.eer for m in per_subject])
    aucs = _clean([m.roc_auc for m in per_subject])
    fars = _clean([m.far_at_reference for m in per_subject])
    frrs = _clean([m.frr_at_reference for m in per_subject])

    return {
        "mean_eer": float(np.mean(eers)) if eers.size else float("nan"),
        "std_eer": float(np.std(eers)) if eers.size else float("nan"),
        "mean_roc_auc": float(np.mean(aucs)) if aucs.size else float("nan"),
        "std_roc_auc": float(np.std(aucs)) if aucs.size else float("nan"),
        "mean_far_at_reference": float(np.mean(fars)) if fars.size else float("nan"),
        "mean_frr_at_reference": float(np.mean(frrs)) if frrs.size else float("nan"),
    }
