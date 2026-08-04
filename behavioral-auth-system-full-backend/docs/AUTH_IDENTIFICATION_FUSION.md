# Module 4: Authentication Engine + Identification Engine + Fusion Engine

## What this module contains

```
backend/app/services/fusion_engine.py         Weighted + dynamic multi-modal confidence fusion
backend/app/services/risk_engine.py           Fused confidence -> explainable RiskLevel
backend/app/services/policy_engine.py         RiskLevel -> PolicyAction (Strategy pattern)
backend/app/services/authentication_engine.py "Does this behavior match the claimed user" - one tick of the CONTINUOUS AUTHENTICATION loop
backend/app/services/identification_engine.py "Which enrolled user does this behavior match" - ranked candidate scoring
backend/app/api/routers/auth.py               POST /api/auth/tick, GET /api/auth/current/{user_id}
backend/app/api/routers/identification.py     POST /api/identification/identify
```

34 new tests this module (147 total project-wide), 96% coverage.

## Key design decisions

**Dynamic fusion weighting handles the realistic case of a quiet modality.** A user who is reading, not typing, produces zero keystroke events in a given tick. Treating a missing modality as "confidence 0" would tank their fused score for doing nothing wrong. Instead, `FusionEngine.fuse()` renormalizes the configured weights across only the modalities that actually reported a score this tick — confirmed by `test_fuse_renormalizes_weights_when_modality_missing`.

**Fusion contributions and risk explanation are the same computation, viewed twice.** `FusionResult.contributions` (weight × score per modality) is exactly the EXPLAINABILITY data the spec asks for ("modality contribution"), and `RiskEngine` reuses the raw per-modality scores to name the single weakest modality in its `reason` string. No separate explainability pass was needed — it falls out of fusion's own bookkeeping.

**Policy Engine uses the Strategy pattern for real, not just in name.** `PolicyStrategy` is an ABC; `DefaultPolicyStrategy` implements the spec's standard ladder (LOW→ALLOW, MEDIUM→WARN, HIGH→STEP_UP, CRITICAL→LOCK). `StrictPolicyStrategy` is a second, genuinely different implementation (escalates to LOCK one level earlier — useful for an exam-proctoring mode) that a test (`test_set_strategy_swaps_behavior_at_runtime`) proves is hot-swappable on the same `PolicyEngine` instance.

**Authentication persists LIVE feature vectors, not just the confidence number.** Every extracted window (all configured sizes, not only canonical) is written via `FeatureVectorRepository`, same as enrollment does. This is what a later Behavior Visualization / Live Monitoring dashboard needs to plot an actual behavioral timeline, not just a confidence line — the raw signal is available in the database, not discarded after scoring.

**`RiskEvent` rows are created only at MEDIUM+ risk; `AuthenticationLog` rows are created every tick.** This matches the spec's LOGGING section (full audit trail always) while keeping the "notable escalation" table (`RiskEvent`) meaningfully sparse rather than duplicating every routine tick.

**Identification scores every non-disabled user, not only fully-`ACTIVE` ones.** A user can have a valid trained model for keystroke before they've finished enrolling mouse and GUI interaction (the modalities required for full `ACTIVE` status per Module 3). Restricting identification candidates to `ACTIVE` users only would make someone unidentifiable during a legitimate partial-enrollment period — `IdentificationEngine` instead scores anyone with *some* active model for the modalities present in the current window, and simply produces no candidate score for a user with no relevant model at all.

## A real bug found and fixed during this module

`DataCollector`'s event buffer was originally keyed by `session_id` alone. Since `EnrollmentEngine`/`AuthenticationEngine` use process-wide singleton collectors (event batches must accumulate across many small HTTP posts), and in *production* `user_id` is a genuinely unique identifier across the one running system, this was fine in practice — but it's the wrong invariant to rely on. Fixed to key by `(user_id, session_id)`, which is correct regardless of how session IDs are generated upstream. This was caught by writing full end-to-end API tests that exercise the *real* shared-singleton router code path (not just the engine in isolation), which is exactly the kind of bug that only surfaces when testing the actual integration, not the unit in isolation.

## Verified

- 34/34 new tests passing, including full test-suite runs in randomized order (via `pytest-randomly`, used to verify order-independence during development, then removed — no dependency on run order remains).
- `FusionEngine`: default weights, dynamic renormalization, contribution-sum invariant, user-scoped override precedence, input validation.
- `RiskEngine`: every threshold boundary, weakest-modality identification, custom threshold persistence and validation.
- `PolicyEngine`: both strategies, runtime strategy swapping.
- `AuthenticationEngine`: no-signal handling, bounded confidence, log/risk-event persistence, LOW risk correctly skips `RiskEvent` creation, CRITICAL risk correctly creates one and maps to LOCK, multi-window-size persistence.
- `IdentificationEngine`: unknown-with-no-candidates, correct ranking of a matching vs. mismatched enrolled user, unknown-threshold enforcement, skips users with no relevant model.
- Full HTTP round-trips for `/api/auth/tick`, `/api/auth/current/{user_id}`, and `/api/identification/identify`, including the no-signal and not-found paths.

## Next module

Model Management API (retrain/rollback/versioning endpoints — the repository logic already exists from Module 1/2, this wires it to HTTP) and the Windows Integration module (`LockWorkStation()`, system tray, notifications) that actually *acts* on the `PolicyAction` this module now produces every tick.
