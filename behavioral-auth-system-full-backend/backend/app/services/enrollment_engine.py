"""
Enrollment Engine.

Orchestrates the ENROLLMENT PHASE described in the spec: collect behavioral
samples over multiple sessions, then generate a personalized behavioral
profile (a trained model) once enough data exists. This is the service
layer the API routers call into — it owns no HTTP concerns and can be unit
tested (and reused by a future CLI/batch enrollment tool) independently of
FastAPI.

Flow for one modality:
1. `start_session()` opens an `EnrollmentSession` row (or returns the
   existing in-progress one — idempotent, since Electron may retry).
2. `ingest_events()` is called repeatedly as Electron posts batches of raw
   events; each call runs them through `DataCollector` ->
   `FeatureExtractionPipeline`, persists resulting feature vectors tagged
   `source=ENROLLMENT`, and advances the session's sample count.
3. Once the session's target sample count is reached, the session is marked
   COMPLETED and `ModelManager.train()` is invoked on every enrollment
   feature vector collected so far for that modality (across ALL of the
   user's enrollment sessions for it, not just this one — satisfying
   "collect behavioral samples over multiple sessions").
4. Once every modality in `REQUIRED_MODALITIES_FOR_ACTIVATION` has a
   trained, active model, the user's status flips from
   PENDING_ENROLLMENT to ACTIVE.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.db.models.enrollment import EnrollmentSession
from app.db.models.enums import EnrollmentStatus, FeatureVectorSource, Modality, UserStatus
from app.ml.model_manager import ModelManager
from app.repositories.enrollment_repository import EnrollmentSessionRepository
from app.repositories.feature_vector_repository import FeatureVectorRepository
from app.repositories.model_repository import ModelRepository
from app.repositories.user_repository import UserRepository
from app.schemas.events import RawEvent
from app.services.data_collector import DataCollector

# Default target sample counts per modality if the caller doesn't specify one.
# "Samples" are counted at the canonical (smallest configured) window size,
# so these roughly correspond to number of ~15s windows of enrollment data.
DEFAULT_ENROLLMENT_TARGETS: dict[Modality, int] = {
    Modality.KEYSTROKE: 50,
    Modality.MOUSE: 50,
    Modality.APPLICATION_USAGE: 30,
    Modality.GUI_INTERACTION: 40,
    Modality.SESSION_CONTEXT: 20,
}

# Modalities that must all have an active, trained model before a user's
# status is promoted from PENDING_ENROLLMENT to ACTIVE. Deliberately a
# subset: session_context and application_usage are supplementary signals,
# not required for basic continuous authentication to function.
REQUIRED_MODALITIES_FOR_ACTIVATION: tuple[Modality, ...] = (
    Modality.KEYSTROKE,
    Modality.MOUSE,
    Modality.GUI_INTERACTION,
)


@dataclass
class IngestResult:
    """Summary of one ingest_events() call, returned to the API layer."""

    enrollment_session_id: int
    modality: Modality
    sample_count: int
    target_sample_count: int
    vectors_persisted: int
    session_completed: bool
    user_activated: bool
    training_metrics: dict | None = field(default=None)


class EnrollmentEngine:
    def __init__(self, session: Session, data_collector: DataCollector | None = None) -> None:
        self.session = session
        self.enrollment_repo = EnrollmentSessionRepository(session)
        self.feature_repo = FeatureVectorRepository(session)
        self.model_repo = ModelRepository(session)
        self.user_repo = UserRepository(session)
        self.model_manager = ModelManager(session)
        self.data_collector = data_collector or DataCollector()

    # ------------------------------------------------------------------ #
    # Session lifecycle
    # ------------------------------------------------------------------ #
    def start_session(
        self, user_id: int, modality: Modality, target_sample_count: int | None = None
    ) -> EnrollmentSession:
        """Idempotent: returns the existing in-progress session for (user, modality) if one exists."""
        existing = self.enrollment_repo.get_active_session(user_id, modality)
        if existing is not None:
            return existing

        target = target_sample_count or DEFAULT_ENROLLMENT_TARGETS.get(modality, 50)
        return self.enrollment_repo.create(
            user_id=user_id,
            modality=modality,
            started_at=dt.datetime.now(dt.timezone.utc),
            target_sample_count=target,
        )

    def ingest_events(
        self,
        user_id: int,
        electron_session_id: str,
        modality: Modality,
        events: list[RawEvent],
        window_end: dt.datetime | None = None,
    ) -> IngestResult:
        active_session = self.enrollment_repo.get_active_session(user_id, modality)
        if active_session is None:
            raise LookupError(
                f"No in-progress enrollment session for user_id={user_id}, "
                f"modality={modality.value}. Call start_session() first."
            )

        canonical_window = self._canonical_window_size()
        extracted = self.data_collector.ingest_and_extract(
            user_id=user_id,
            session_id=electron_session_id,
            events=events,
            window_end=window_end,
            source=FeatureVectorSource.ENROLLMENT,
        )

        persisted_count = 0
        canonical_count = 0
        for vector in extracted:
            if vector.modality != modality:
                # This modality's enrollment call may still see incidental
                # events of other modalities in the same batch; only this
                # modality's vectors count toward this enrollment session.
                continue
            self.feature_repo.create(
                user_id=vector.user_id,
                modality=vector.modality,
                window_start=vector.window_start,
                window_end=vector.window_end,
                window_size_seconds=vector.window_size_seconds,
                features=vector.features,
                source=vector.source,
            )
            persisted_count += 1
            if vector.window_size_seconds == canonical_window:
                canonical_count += 1

        new_sample_count = active_session.sample_count + canonical_count
        self.enrollment_repo.update(active_session.id, sample_count=new_sample_count)

        session_completed = False
        user_activated = False
        training_metrics: dict | None = None

        if new_sample_count >= active_session.target_sample_count:
            training_metrics = self._complete_session(active_session, modality, user_id)
            session_completed = True
            user_activated = self._maybe_activate_user(user_id)

        return IngestResult(
            enrollment_session_id=active_session.id,
            modality=modality,
            sample_count=new_sample_count,
            target_sample_count=active_session.target_sample_count,
            vectors_persisted=persisted_count,
            session_completed=session_completed,
            user_activated=user_activated,
            training_metrics=training_metrics,
        )

    def abandon_session(self, session_id: int) -> EnrollmentSession:
        """Mark an in-progress session as insufficient (e.g. user logged off mid-enrollment)."""
        return self.enrollment_repo.mark_insufficient(session_id)

    # ------------------------------------------------------------------ #
    # Status reporting
    # ------------------------------------------------------------------ #
    def get_status(self, user_id: int) -> dict[Modality, dict]:
        """Per-modality enrollment progress, for the ENROLLMENT WIZARD dashboard."""
        status: dict[Modality, dict] = {}
        for modality in Modality:
            sessions = self.enrollment_repo.list_for_user(user_id, modality)
            active_session = self.enrollment_repo.get_active_session(user_id, modality)
            total_samples = self.enrollment_repo.total_completed_samples(
                user_id, modality
            ) + (active_session.sample_count if active_session is not None else 0)
            active_model = self.model_repo.get_active(user_id, modality)
            
            target = (
                active_session.target_sample_count
                if active_session is not None
                else DEFAULT_ENROLLMENT_TARGETS.get(modality, 50)
            )
            status[modality] = {
                "sessions_completed": sum(
                    1 for s in sessions if s.status == EnrollmentStatus.COMPLETED
                ),
                "total_samples_collected": total_samples,
                "target_sample_count": target,
                "in_progress": active_session is not None,
                "has_active_model": active_model is not None,
                "model_version": active_model.version if active_model else None,
            }
        return status

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #
    def _complete_session(
        self, active_session: EnrollmentSession, modality: Modality, user_id: int
    ) -> dict:
        self.enrollment_repo.complete_session(
            active_session.id, sample_count=active_session.sample_count
        )

        canonical_window = self._canonical_window_size()
        all_vectors = self.feature_repo.enrollment_vectors(user_id, modality)
        feature_dicts = [
            v.features for v in all_vectors if v.window_size_seconds == canonical_window
        ]

        result = self.model_manager.train(user_id, modality, feature_dicts)
        return result

    def _maybe_activate_user(self, user_id: int) -> bool:
        all_required_enrolled = all(
            self.model_repo.get_active(user_id, modality) is not None
            for modality in REQUIRED_MODALITIES_FOR_ACTIVATION
        )
        if not all_required_enrolled:
            return False

        user = self.user_repo.get_or_raise(user_id)
        if user.status != UserStatus.ACTIVE:
            self.user_repo.set_status(user_id, UserStatus.ACTIVE)
        return True

    def _canonical_window_size(self) -> int:
        return min(self.data_collector.pipeline.window_sizes_seconds)
