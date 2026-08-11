"""
Retraining Service.

Closes a real gap in the original design: `ModelManager.train()` was only
ever called once, at the end of enrollment (`EnrollmentEngine._complete_session`).
After that, a user's model is frozen forever — it never learns from the
LIVE feature vectors that keep accumulating every authentication tick, so it
can't adapt to genuine behavioral drift (different apps, energy levels,
posture, or just natural variation the original ~50-sample enrollment
window didn't cover). That staleness is what produces false rejects on a
genuine user over time.

This service is called from `AuthenticationEngine.run_tick()` after each
tick (see the two-line hook there) and decides, per (user, modality),
whether it's time to retrain — and if so, on what data.

SAFETY — why this isn't "just retrain on all LIVE data":
A system that continuously retrains on whatever comes in is vulnerable to a
slow-poisoning attack: an impostor's own LIVE feature vectors (persisted by
`AuthenticationEngine` regardless of how low they scored) would otherwise
get folded into the next training set, gradually widening the model's
learned "normal" envelope to include impostor behavior. This service uses a
self-training filter — a LIVE vector only qualifies for retraining if the
CURRENT model already scored it at or above `retrain_min_modality_confidence`
for that modality (matched via the `AuthenticationLog` row from the same
tick). That stops obvious-impostor data from poisoning the retrain.

LIMITATION, stated plainly: this filter does NOT fix a model that's already
too strict for genuine behavioral variation — if the current model
distrusts genuine-you, it will keep distrusting genuine-you and those
samples won't pass the floor either, so retraining alone won't rescue a
badly-calibrated first model. Combine with richer initial enrollment data
(more samples, more contexts) for that. What this service guarantees is
narrower and more important: retraining never trusts data the current model
itself flagged as suspicious.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models.enums import FeatureVectorSource, Modality
from app.ml.model_manager import ModelManager
from app.repositories.auth_log_repository import AuthenticationLogRepository
from app.repositories.feature_vector_repository import FeatureVectorRepository
from app.repositories.model_repository import ModelRepository


@dataclass
class RetrainDecision:
    retrained: bool
    reason: str
    new_live_samples_seen: int = 0
    trusted_live_samples_used: int = 0
    untrusted_live_samples_skipped: int = 0
    training_result: dict[str, Any] | None = None


def _ensure_aware(value: dt.datetime) -> dt.datetime:
    """
    SQLite has no native timezone-aware datetime type, and SQLAlchemy's
    default SQLite dialect does not restore timezone info on read even for
    columns declared DateTime(timezone=True) — confirmed empirically on
    this project (TypeError: can't subtract offset-naive and offset-aware
    datetimes). Every datetime this codebase writes is UTC
    (dt.datetime.now(dt.timezone.utc)), so a naive value read back is
    safely assumed to already represent UTC — this only restores the
    missing tzinfo marker, it never shifts the actual instant.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=dt.timezone.utc)
    return value


class RetrainingService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.settings = get_settings()
        self.model_repo = ModelRepository(session)
        self.feature_repo = FeatureVectorRepository(session)
        self.auth_log_repo = AuthenticationLogRepository(session)
        self.model_manager = ModelManager(session)

    def maybe_retrain(self, user_id: int, modality: Modality) -> RetrainDecision:
        """
        Cheap checks first (no vector queries) so this is safe to call after
        every single auth tick without meaningfully slowing it down — the
        expensive path (pulling and filtering LIVE vectors) only runs once
        both thresholds already look likely to pass.
        """
        active_model = self.model_repo.get_active(user_id, modality)
        if active_model is None:
            return RetrainDecision(retrained=False, reason="no_active_model")

        now = dt.datetime.now(dt.timezone.utc)
        trained_at = _ensure_aware(active_model.trained_at)
        hours_since_trained = (now - trained_at).total_seconds() / 3600.0
        if hours_since_trained < self.settings.retrain_min_interval_hours:
            return RetrainDecision(retrained=False, reason="interval_not_elapsed")

        canonical_window = self._canonical_window_size()
        lookback_cutoff = now - dt.timedelta(days=self.settings.retrain_lookback_days)

        live_vectors = [
            v
            for v in self.feature_repo.list_for_user(
                user_id, modality=modality, source=FeatureVectorSource.LIVE, since=lookback_cutoff
            )
            if v.window_size_seconds == canonical_window
        ]
        new_since_last_train = [v for v in live_vectors if _ensure_aware(v.window_end) > trained_at]

        if len(new_since_last_train) < self.settings.retrain_min_new_live_samples:
            return RetrainDecision(
                retrained=False,
                reason="not_enough_new_samples",
                new_live_samples_seen=len(new_since_last_train),
            )

        trusted, untrusted_count = self._filter_trustworthy(user_id, modality, live_vectors)
        if not trusted:
            return RetrainDecision(
                retrained=False,
                reason="no_trusted_live_samples",
                new_live_samples_seen=len(new_since_last_train),
                untrusted_live_samples_skipped=untrusted_count,
            )

        enrollment_vectors = self.feature_repo.enrollment_vectors(user_id, modality)
        # BUG FIX: enrollment_vectors() returns ALL window sizes (15/30/60/120s
        # — the pipeline persists a vector per configured window size from a
        # single ingest, same as EnrollmentEngine._complete_session does).
        # That method correctly filters to canonical-window-only before
        # training; this one didn't, silently mixing differently-aggregated
        # feature scales into the training set alongside the (correctly
        # canonical-only) `trusted` live vectors. Live scoring during real
        # auth ticks is ALWAYS canonical-window, so training on a mix taught
        # the model an inconsistent notion of "normal" — fixed to match.
        canonical_enrollment_vectors = [
            v for v in enrollment_vectors if v.window_size_seconds == canonical_window
        ]
        feature_dicts = [v.features for v in canonical_enrollment_vectors] + [
            v.features for v in trusted
        ]

        training_result = self.model_manager.train(user_id, modality, feature_dicts)

        return RetrainDecision(
            retrained=True,
            reason="retrained",
            new_live_samples_seen=len(new_since_last_train),
            trusted_live_samples_used=len(trusted),
            untrusted_live_samples_skipped=untrusted_count,
            training_result=training_result,
        )

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #
    def _filter_trustworthy(
        self, user_id: int, modality: Modality, live_vectors: list
    ) -> tuple[list, int]:
        """
        Keeps only LIVE vectors whose originating tick's AuthenticationLog
        shows this modality scored >= retrain_min_modality_confidence —
        the self-training safety filter described in the module docstring.
        Matched by exact window_end == log.timestamp, since both are
        derived from the same tick's window_end in AuthenticationEngine.
        """
        if not live_vectors:
            return [], 0

        earliest = min(v.window_end for v in live_vectors)
        logs = self.auth_log_repo.list_recent(
            limit=100_000, predicted_user_id=user_id, since=earliest
        )
        scores_by_timestamp = {log.timestamp: log.modality_scores for log in logs}

        floor = self.settings.retrain_min_modality_confidence
        trusted = []
        untrusted_count = 0
        for vector in live_vectors:
            modality_scores = scores_by_timestamp.get(vector.window_end)
            score = modality_scores.get(modality.value) if modality_scores else None
            if score is not None and score >= floor:
                trusted.append(vector)
            else:
                untrusted_count += 1
        return trusted, untrusted_count

    def _canonical_window_size(self) -> int:
        return min(self.settings.rolling_window_sizes_seconds)
