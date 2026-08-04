"""
Continuous Identification Engine.

Answers a different question than `AuthenticationEngine`: not "does this
behavior match the *claimed* user" but "which enrolled user, if any, does
this behavior most resemble". Scores the same feature vectors against every
ACTIVE enrolled user's models, fuses per-user, and ranks.

Per spec: returns the most likely user, its confidence, a ranked candidate
list, and "Unknown" if the top confidence doesn't clear
`identification_unknown_threshold`.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.db.models.enums import Modality, UserStatus
from app.ml.model_manager import ModelManager
from app.repositories.user_repository import UserRepository
from app.services.fusion_engine import FusionEngine

DEFAULT_UNKNOWN_THRESHOLD = 0.40


@dataclass
class CandidateScore:
    user_id: int
    username: str
    fused_confidence: float
    modality_scores: dict[Modality, float]


@dataclass
class IdentificationResult:
    most_likely_user_id: int | None
    most_likely_username: str | None
    confidence: float
    ranked_candidates: list[CandidateScore]
    is_unknown: bool


class IdentificationEngine:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.model_manager = ModelManager(session)
        self.user_repo = UserRepository(session)
        self.fusion_engine = FusionEngine(session)

    def identify(
        self,
        feature_vectors: dict[Modality, dict[str, float]],
        unknown_threshold: float = DEFAULT_UNKNOWN_THRESHOLD,
    ) -> IdentificationResult:
        """
        `feature_vectors` is {modality: {feature_name: value}} for the current
        (unknown-identity) behavior window. Every active enrolled user is
        scored against it; the ranked list is sorted highest-confidence first.
        """
        candidates: list[CandidateScore] = []

        candidate_pool = [
            user for user in self.user_repo.list() if user.status != UserStatus.DISABLED
        ]

        for user in candidate_pool:
            modality_scores: dict[Modality, float] = {}
            for modality, features in feature_vectors.items():
                score = self.model_manager.score(user.id, modality, features)
                if score is not None:
                    modality_scores[modality] = score

            if not modality_scores:
                continue

            fusion_result = self.fusion_engine.fuse(modality_scores, user_id=user.id)
            if fusion_result is None:
                continue

            candidates.append(
                CandidateScore(
                    user_id=user.id,
                    username=user.username,
                    fused_confidence=fusion_result.fused_confidence,
                    modality_scores=modality_scores,
                )
            )

        candidates.sort(key=lambda c: c.fused_confidence, reverse=True)

        if not candidates:
            return IdentificationResult(
                most_likely_user_id=None,
                most_likely_username=None,
                confidence=0.0,
                ranked_candidates=[],
                is_unknown=True,
            )

        top = candidates[0]
        is_unknown = top.fused_confidence < unknown_threshold

        return IdentificationResult(
            most_likely_user_id=None if is_unknown else top.user_id,
            most_likely_username=None if is_unknown else top.username,
            confidence=top.fused_confidence,
            ranked_candidates=candidates,
            is_unknown=is_unknown,
        )
