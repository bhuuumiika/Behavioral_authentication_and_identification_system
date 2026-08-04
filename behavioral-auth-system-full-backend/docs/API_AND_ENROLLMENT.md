# Module 3: FastAPI Service + Enrollment Engine

## What this module contains

```
backend/app/api/deps.py             get_db re-export + require_internal_api_key (request validation)
backend/app/api/schemas.py           API request/response models, discriminated event union
backend/app/api/routers/users.py     User CRUD endpoints
backend/app/api/routers/enrollment.py  Enrollment start/events/status/abandon endpoints
backend/app/api/main.py              FastAPI app factory, lifespan (init_db), exception handlers
backend/app/services/data_collector.py   In-memory raw-event buffer, feeds the extraction pipeline, auto-prunes
backend/app/services/enrollment_engine.py  Multi-session enrollment orchestration -> triggers ModelManager.train()
```

50 new tests this module (113 total project-wide), 95% coverage.

## Key design decisions

**Service layer owns zero HTTP concerns.** `EnrollmentEngine` and `DataCollector` are plain Python classes taking a SQLAlchemy `Session`, with no FastAPI imports. Routers are a thin translation layer: parse request -> call engine method -> catch `LookupError`/`ValueError` -> map to HTTP status -> serialize response. This means the enrollment flow is fully unit-testable without spinning up HTTP at all (see `test_enrollment_engine.py`), and the same engine could be driven by a future CLI enrollment tool with no changes.

**`DataCollector` is a process-wide singleton, deliberately.** Electron posts small event batches every few seconds during one enrollment session; features can only be extracted once enough events have accumulated across several such posts. The collector is instantiated once in `app/api/routers/enrollment.py` (not per-request) so its in-memory buffer actually persists across the request boundary. Each call still prunes anything older than the largest configured window, so this doesn't grow unbounded over a long session — see `docs/PERFORMANCE_BUDGET.md`.

**"Sample count" is defined precisely: canonical-window vectors only.** The pipeline produces one feature vector per (modality, window size) per extraction call — e.g. a single event batch might yield a 15s vector *and* a 30s vector *and* a 60s vector, all from overlapping data. Counting all of those toward the enrollment target would inflate progress by however many window sizes are configured. `EnrollmentEngine` counts progress only at the smallest configured window size (the "canonical" one), and training uses only that same canonical set — so the feature space fed to `ModelManager.train()` is homogeneous.

**Enrollment aggregates across sessions, per the spec.** `_complete_session()` doesn't train on just the session that happened to cross the target — it pulls every `ENROLLMENT`-tagged feature vector for that (user, modality) via `FeatureVectorRepository.enrollment_vectors()`, satisfying "collect behavioral samples over multiple sessions" directly.

**User activation requires multiple modalities, not just one.** `REQUIRED_MODALITIES_FOR_ACTIVATION` (keystroke, mouse, GUI interaction) must all have an active trained model before `User.status` flips to `ACTIVE`. Application usage and session context are treated as supplementary signals rather than gating enrollment — arms a user for continuous authentication once the core behavioral signature exists, without waiting on the slower-to-accumulate contextual modalities.

**Request validation, per the SECURITY requirement.** Every route (except `/api/health`) requires an `X-Internal-Api-Key` header matching `Settings.resolved_internal_api_secret`, verified in `test_api_enrollment.py::test_missing_api_key_rejected`. Like the encryption key, an unset secret falls back to a deterministic per-machine dev value with an explicit startup warning — never silently open in a way that looks secure.

**Discriminated unions for event parsing.** `AnyRawEvent` in `app/api/schemas.py` uses `Field(discriminator="modality")` rather than a bare `Union`, so FastAPI/Pydantic picks the correct concrete event type deterministically by the `modality` literal field instead of trying each type in sequence — faster and avoids ambiguous-match edge cases as more event types are added.

## Verified

- 50/50 new tests passing: `DataCollector` buffering/pruning, `EnrollmentEngine` full lifecycle (idempotent start, progress tracking, completion-triggers-training, multi-modality activation gating, abandonment), and full HTTP round-trips through `TestClient` for every endpoint including the 401/404/409 error paths.
- Confirmed end-to-end via API test: POST enrollment events -> feature extraction -> model training -> queryable via status endpoint, all through real HTTP requests hitting the real router/service/repository stack (only the DB session and API-key check are overridden for test isolation).
- Fixed a FastAPI 204-response assertion issue and a deprecated `on_event` startup hook (migrated to the `lifespan` context manager) during this module's build.

## Next module

Authentication Engine + Identification Engine + Fusion Engine — the continuous-authentication loop that calls `ModelManager.score()` on a live event stream, fuses per-modality confidence, and produces the `AuthenticationLog`/`RiskEvent` rows Module 1 already has tables for.
