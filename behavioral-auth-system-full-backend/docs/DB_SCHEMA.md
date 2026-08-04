# Module 1: Database Schema & Repository Layer

## What this module contains

```
backend/app/core/config.py          Centralized settings (env-driven), retention policy enum
backend/app/db/base.py              Declarative Base + TimestampMixin
backend/app/db/types.py             EncryptedJSON column type (Fernet, at-rest encryption)
backend/app/db/session.py           Engine/session factory, init_db(), FastAPI get_db() dependency
backend/app/db/models/              8 ORM models (see below)
backend/app/repositories/           Repository-pattern data access, one per entity
backend/tests/                      26 pytest tests, 86% coverage on this module
```

## Tables

| Table | Purpose |
|---|---|
| `users` | Enrolled users, one row per person |
| `enrollment_sessions` | One row per (user, modality, enrollment pass) |
| `feature_vectors` | **Persistent** behavioral data — encrypted feature dicts per rolling window |
| `ml_models` | Versioned Isolation Forest (or future model) artifacts, one active version per (user, modality) |
| `authentication_logs` | Immutable per-tick audit trail of every auth decision |
| `risk_events` | Notable risk escalations (medium+), linked to the triggering auth log row |
| `settings` | Global or per-user configuration, JSON-valued |
| `raw_event_archive` | Opt-in only (Research Mode), auto-expiring |

Full column-level detail is in the model source files themselves — each has a docstring explaining *why* it exists, not just what it stores.

## Key design decisions

**Encryption at rest.** Any column holding derived behavioral data (`FeatureVector.features`, `MLModel.metrics`/`hyperparameters`, `AuthenticationLog.modality_scores`, `RiskEvent.contributing_modalities`, `Setting.value`) uses the custom `EncryptedJSON` TypeDecorator, which transparently encrypts on write and decrypts on read using Fernet symmetric encryption. This was verified end-to-end: the raw SQLite bytes on disk contain no plaintext feature names. The encryption key is sourced from `BBA_ENCRYPTION_KEY`; a deterministic per-machine fallback exists only for local development and is explicitly documented as unsuitable for production.

**Repository Pattern, not raw ORM access.** `BaseRepository[ModelT]` (Generic) supplies CRUD; every entity gets a subclass adding domain-specific queries (e.g. `ModelRepository.activate()` enforces the "one active model version per user/modality" invariant in one place, `SettingsRepository.get_value()` implements user-override-beats-global precedence). Business logic in later modules (enrollment engine, auth engine, etc.) will depend only on repository interfaces — never on `Session`/`select()` directly — which keeps those modules unit-testable in isolation and makes a future swap to Postgres a one-file change.

**Raw events never persisted by default.** There is deliberately no "raw events" table in the default path — only `FeatureVector` rows (already reduced, already encrypted) are written. `RawEventArchive` exists but stays empty unless Research Mode + an explicit retention policy is turned on, and carries its own `expires_at` for enforced cleanup. This matches the spec's privacy-first default.

**SQLite pragmas.** `session.py` turns on `PRAGMA foreign_keys=ON` (SQLite disables this by default, and the schema relies on cascades) and WAL journal mode (so the live authentication loop writing logs doesn't block the dashboard's read queries).

## Verified

- 26/26 tests passing (CRUD, filtering, encryption round-trip, active-model-version invariant, settings override precedence, cascade behavior).
- Manual end-to-end smoke test against a real on-disk SQLite file confirms `init_db()`, encryption, and foreign-key enforcement all work outside the test fixture.

## Next module

Feature extraction + Isolation Forest model layer, which will read/write through `FeatureVectorRepository` and `ModelRepository` built here.
