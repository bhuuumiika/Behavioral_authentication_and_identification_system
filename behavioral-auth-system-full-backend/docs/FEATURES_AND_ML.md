# Module 2: Feature Extraction + Machine Learning Models

## What this module contains

```
backend/app/schemas/events.py       Pydantic schemas for raw behavioral events (the Electron -> API wire format)
backend/app/features/base.py        Abstract FeatureExtractor (Strategy pattern) + shared math helpers
backend/app/features/keystroke.py   Hold time, flight time, digraph/trigraph latency, typing speed, rhythm, errors, pauses, bursts
backend/app/features/mouse.py       Velocity, acceleration, curvature, distance, clicks, drags, scroll, idle time, movement entropy
backend/app/features/application_usage.py   App switching, time-per-app, usage entropy, dominant app ratio
backend/app/features/session_context.py     Active/idle duration, interruptions, cyclical time-of-day/day-of-week encoding
backend/app/features/gui_interaction.py     26 GUI event types -> frequencies, decision time, widget transition entropy, input device preference
backend/app/features/pipeline.py    Orchestrates all of the above across multiple rolling window sizes
backend/app/ml/base.py              Abstract BaseAnomalyModel (Strategy pattern), future-proofed for deep models
backend/app/ml/isolation_forest_model.py   Primary model per spec, calibrated to [0,1] confidence
backend/app/ml/statistical_model.py        Mean/median/std/z-score/CI model - cold-start fallback + explainability
backend/app/ml/registry.py          Factory pattern: algorithm name -> model class
backend/app/ml/model_manager.py     Training, versioning, persistence, scoring orchestration
```

63 tests, 92% coverage across the full project so far.

## Key design decisions

**Strategy pattern for both extractors and models.** `FeatureExtractor` and `BaseAnomalyModel` are abstract interfaces. `FeatureExtractionPipeline` and `ModelManager` (the two "Context" classes) never know the internals of any one modality or algorithm. Adding keystroke feature #10 or a brand-new LSTM model means writing one new class and registering it — zero changes to orchestration code.

**Stable feature schema per modality.** Each extractor declares `FEATURE_NAMES`, an ordered tuple. This is what lets a Python dict (which has no guaranteed meaning to order) become a numpy array with a *consistent column order* every time — critical since the ML models are trained and scored on raw arrays, not dicts. `fill_missing()` guarantees every extractor always returns the full schema (missing signal -> `0.0`, a neutral default), so a window with zero scroll events still produces a valid, fixed-shape vector rather than a partial one that would corrupt column alignment.

**Cold-start-aware algorithm selection.** Isolation Forest needs a reasonable number of samples to build a stable forest. Below `min_enrollment_samples_isolation_forest` (default 30), `ModelManager` automatically trains a `StatisticalProfileModel` instead, so a user has *some* protection after their very first enrollment session rather than none. This also gives the (later) Risk Engine an explainability path: statistical z-scores are directly interpretable ("your flight time was 4.2 std devs from your usual pattern"), whereas raw Isolation Forest internals aren't.

**Calibrated confidence, not raw model output.** `IsolationForest.decision_function()` has no fixed range and is centered differently depending on the data. `IsolationForestModel` calibrates against the 5th/95th percentile of *training* scores at fit time, then linearly maps future scores into `[0, 1]` and clips. Every model in the system — regardless of algorithm — promises the same `[0, 1]` confidence contract, which is what lets `ModelManager.score()` be algorithm-agnostic.

**Privacy-conscious event schema.** `KeystrokeEvent` captures `key_category` (letter/digit/space/backspace), never the literal key. `GuiInteractionEvent` captures an opaque `widget_id`, never widget text content. `ApplicationUsageEvent` hashes window titles. This isn't just a nice-to-have — it means the raw event stream itself (even before feature extraction, even in Research Mode) can't reconstruct what someone typed or read.

**Model caching is safe by construction.** `ModelManager` caches loaded model objects in memory keyed by file path. This is safe indefinitely (not just for a TTL) because every trained version gets its own immutable `.joblib` file — `activate()`/`rollback()` only ever change which *row* is marked active, never rewrite an existing version's file.

## Verified

- 63/63 tests passing: every extractor tested against hand-constructed event sequences with known expected values (e.g. exact typing speed, exact hold time, exact idle ratio) — not just "does it run without crashing."
- Isolation Forest: confirmed outliers score meaningfully lower confidence than typical samples, confirmed scores always bounded in `[0,1]` even against wildly out-of-distribution input, confirmed save/load round-trips produce identical scores.
- Statistical model: confirmed confidence decreases monotonically with deviation, confirmed constant-valued features don't cause divide-by-zero, confirmed per-feature z-scores correctly flag the perturbed feature.
- `ModelManager` end-to-end: trained through the real `ModelRepository`, confirmed cold-start algorithm switch at the sample-count threshold, confirmed versioning/activation/rollback invariants hold through the database.

## Next module

FastAPI service + enrollment engine — the HTTP/WebSocket layer that receives event batches from Electron, drives `FeatureExtractionPipeline` and `ModelManager` during enrollment, and exposes the endpoints sketched in the original architecture doc.
