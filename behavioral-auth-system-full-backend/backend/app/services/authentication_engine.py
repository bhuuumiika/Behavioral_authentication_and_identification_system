"""
Continuous Authentication Engine.

This is the module the spec's CONTINUOUS AUTHENTICATION section describes
running "every fixed interval": collect data, extract features, predict
confidence, fuse modalities, compute risk, take action. One call to
`run_tick()` performs exactly one such cycle for one claimed user.

Persists two things per tick:
- An `AuthenticationLog` row ALWAYS (the full audit trail, regardless of
  risk level) — satisfies LOGGING requirements.
- A `RiskEvent` row only when risk is MEDIUM or above — routine LOW-risk
  ticks don't need a separate escalation record, just the log line.

Also persists the LIVE feature vectors extracted this tick (same as
enrollment does with `source=ENROLLMENT`), which is what lets the
Behavior Visualization / Live Monitoring dashboard (a later module) plot a
timeline of actual behavioral data over a session, not just confidence
numbers.

Finally, `_enforce_policy()` is where the decided `PolicyAction` actually
DOES something in the real world: WARN/STEP_UP publish a `NotificationEvent`
through `NotificationService` (Observer pattern — see notification_service.py),
and CRITICAL additionally calls `WindowsControlModule.lock_workstation()`.
ALLOW and LOG never do anything beyond the persistence above, matching the
spec's "continue silently" / "log event" policy descriptions.
"""
from __future__ import annotations
from app.core.config import get_settings

import datetime as dt
import logging
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.db.models.enums import FeatureVectorSource, Modality, PolicyAction, RiskLevel
from app.ml.model_manager import ModelManager
from app.platform.windows_control import ControlActionResult, WindowsControlModule
from app.repositories.auth_log_repository import AuthenticationLogRepository
from app.repositories.feature_vector_repository import FeatureVectorRepository
from app.repositories.risk_event_repository import RiskEventRepository
from app.schemas.events import RawEvent
from app.services.data_collector import DataCollector
from app.services.fusion_engine import FusionEngine
from app.services.notification_service import NotificationEvent, NotificationService
from app.services.policy_engine import PolicyEngine
from app.services.retraining_service import RetrainingService
from app.services.risk_engine import RiskEngine

logger = logging.getLogger(__name__)

# Risk levels at or above this are escalated to a RiskEvent row, not just an
# AuthenticationLog line. Kept as a plain set (not a Setting) since it maps
# directly to the RiskLevel enum's own ordering, not a tunable business rule.
_ESCALATED_RISK_LEVELS = {RiskLevel.MEDIUM, RiskLevel.HIGH, RiskLevel.CRITICAL}


@dataclass
class AuthTickResult:
    has_signal: bool
    fused_confidence: float | None = None
    risk_level: RiskLevel | None = None
    policy_action: str | None = None
    reason: str | None = None
    modality_scores: dict[Modality, float] | None = None
    authentication_log_id: int | None = None
    risk_event_id: int | None = None
    enforcement_result: ControlActionResult | None = None


class AuthenticationEngine:
    def __init__(
        self,
        session: Session,
        data_collector: DataCollector | None = None,
        windows_control: WindowsControlModule | None = None,
        notification_service: NotificationService | None = None,
    ) -> None:
        self.session = session
        self.settings = get_settings()
        self.model_manager = ModelManager(session)
        self.feature_repo = FeatureVectorRepository(session)
        self.auth_log_repo = AuthenticationLogRepository(session)
        self.risk_repo = RiskEventRepository(session)
        self.fusion_engine = FusionEngine(session)
        self.risk_engine = RiskEngine(session)
        self.policy_engine = PolicyEngine()
        self.retraining_service = RetrainingService(session)
        self.data_collector = data_collector or DataCollector()
        self.windows_control = windows_control or WindowsControlModule()
        self.notification_service = notification_service or NotificationService()

    def run_tick(
        self,
        user_id: int,
        session_id: str,
        events: list[RawEvent],
        window_end: dt.datetime | None = None,
    ) -> AuthTickResult:
        canonical_window = min(self.data_collector.pipeline.window_sizes_seconds)

        extracted = self.data_collector.ingest_and_extract(
            user_id=user_id,
            session_id=session_id,
            events=events,
            window_end=window_end,
            source=FeatureVectorSource.LIVE,
        )

        modality_scores: dict[Modality, float] = {}
        tick_timestamp = window_end or dt.datetime.now(dt.timezone.utc)

        for vector in extracted:
            # Persist every extracted window size for the dashboard timeline,
            # but only the canonical window feeds the live scoring decision
            # (same reasoning as EnrollmentEngine: mixing window sizes into
            # one scoring input would distort feature scale/meaning).
            self.feature_repo.create(
                user_id=vector.user_id,
                modality=vector.modality,
                window_start=vector.window_start,
                window_end=vector.window_end,
                window_size_seconds=vector.window_size_seconds,
                features=vector.features,
                source=vector.source,
            )
            if vector.window_size_seconds != canonical_window:
                continue

            score = self.model_manager.score(user_id, vector.modality, vector.features)
            if score is not None:
                modality_scores[vector.modality] = score

        if not modality_scores:
            return AuthTickResult(has_signal=False)

        fusion_scores = {
            modality: score
            for modality, score in modality_scores.items()
            if self._is_reliable_for_fusion(user_id, modality)
        }

        if not fusion_scores:
            self._maybe_retrain_scored_modalities(user_id, modality_scores)
            return AuthTickResult(has_signal=False)

        fusion_result = self.fusion_engine.fuse(fusion_scores, user_id=user_id)
        assert fusion_result is not None

        risk_assessment = self.risk_engine.assess(
            fusion_result.fused_confidence, fusion_scores, user_id=user_id
        )
        policy_action = self.policy_engine.decide(risk_assessment.risk_level)

        log = self.auth_log_repo.create(
            timestamp=tick_timestamp,
            predicted_user_id=user_id,
            actual_user_id=None,
            confidence=fusion_result.fused_confidence,
            modality_scores={m.value: s for m, s in modality_scores.items()},
            risk_level=risk_assessment.risk_level,
            policy_action=policy_action,
            reason=risk_assessment.reason,
        )

        risk_event_id: int | None = None
        if risk_assessment.risk_level in _ESCALATED_RISK_LEVELS:
            risk_event = self.risk_repo.create(
                timestamp=tick_timestamp,
                risk_level=risk_assessment.risk_level,
                confidence=fusion_result.fused_confidence,
                contributing_modalities={
                    m.value: c for m, c in fusion_result.contributions.items()
                },
                authentication_log_id=log.id,
            )
            risk_event_id = risk_event.id

        enforcement_result = self._enforce_policy(policy_action, risk_assessment, user_id)

        self._maybe_retrain_scored_modalities(user_id, modality_scores)

        return AuthTickResult(
            has_signal=True,
            fused_confidence=fusion_result.fused_confidence,
            risk_level=risk_assessment.risk_level,
            policy_action=policy_action.value,
            reason=risk_assessment.reason,
            modality_scores=modality_scores,
            authentication_log_id=log.id,
            risk_event_id=risk_event_id,
            enforcement_result=enforcement_result,
        )

    def _enforce_policy(
        self, policy_action: PolicyAction, risk_assessment, user_id: int
    ) -> ControlActionResult | None:
        """
        Turns a decided `PolicyAction` into an actual effect. ALLOW and LOG
        are intentionally no-ops beyond the AuthenticationLog row already
        written — "continue silently" / "log event" per spec. WARN and
        STEP_UP notify; CRITICAL notifies AND locks the workstation.
        """
        if policy_action == PolicyAction.ALLOW:
            return None

        if policy_action == PolicyAction.LOG:
            return None

        if policy_action == PolicyAction.WARN:
            self.notification_service.publish(
                NotificationEvent(
                    level="warning",
                    title="Unusual activity detected",
                    message=risk_assessment.reason,
                    user_id=user_id,
                )
            )
            return None

        if policy_action == PolicyAction.STEP_UP:
            self.notification_service.publish(
                NotificationEvent(
                    level="step_up",
                    title="Elevated risk detected",
                    message=risk_assessment.reason,
                    user_id=user_id,
                )
            )
            
            return None

        if policy_action == PolicyAction.LOCK:
            self.notification_service.publish(
                NotificationEvent(
                    level="critical",
                    title="Workstation locked",
                    message=risk_assessment.reason,
                    user_id=user_id,
                )
            )
            return self.windows_control.lock_workstation()

        return None


    
    def _maybe_retrain_scored_modalities(
        self, user_id: int, modality_scores: dict[Modality, float]
    ) -> None:
        for modality in modality_scores:
            try:
                self.retraining_service.maybe_retrain(user_id, modality)
            except Exception:
                logger.exception(
                    "Retraining check failed for user_id=%s modality=%s", user_id, modality.value
                )
                continue


    def _is_reliable_for_fusion(self, user_id: int, modality: Modality) -> bool:
        active_model = self.model_manager.repo.get_active(user_id, modality)
        if active_model is None:
            return False
        return active_model.training_sample_count >= self.settings.min_reliable_training_samples_for_fusion        