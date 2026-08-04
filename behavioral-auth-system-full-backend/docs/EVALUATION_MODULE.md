# Module 6: Evaluation Module (offline benchmarking)

## What this module contains

```
backend/app/evaluation/metrics.py            FAR/FRR curve, EER, ROC-AUC
backend/app/evaluation/datasets.py           CMU-format CSV loader (real) + synthetic generator
backend/app/evaluation/evaluator.py          EvaluationService — trains/scores via the real ML layer
backend/app/api/schemas_evaluation.py        Request/response schemas
backend/app/api/routers/evaluation.py        POST /api/evaluation/dataset/upload, /run, GET /algorithms
backend/tests/                               25 new pytest tests
```

## Why this module exists

The production system trains one model per (user, modality) on that user's
own behavior — there is no population dataset to validate accuracy against
in-app (see Module 1's privacy-first design: raw events aren't even
persisted by default). That makes it impossible to answer "is our Isolation
Forest / feature extraction actually any good?" from production data alone.

This module answers that question offline, against a public benchmark
(CMU Keystroke Dynamics Benchmark Dataset format, and by extension any
dataset sharing its subject/H./DD./UD. column shape, e.g. a normalized
GREYC export), while reusing the *exact* production model code
(`app.ml.registry.create_model`, `BaseAnomalyModel.fit`/`.score`) rather
than a parallel reimplementation. It never touches the database or a real
user's data.

## Key design decisions

**Reuses the real ML layer, not a copy of it.** `EvaluationService` calls
`create_model(algorithm)` from the same registry `ModelManager` uses, and
the same `fit`/`score` contract (confidence in `[0, 1]`, 1.0 = consistent
with the enrolled profile). A benchmark that tested a reimplementation
wouldn't tell you anything about the code that actually runs in production.

**Per-subject train/test protocol matches the source literature.** Each
subject's own repetitions split into a training set and a held-out genuine
test set (`train_fraction`, default 50/50); impostor test samples are the
first `impostor_reps_per_subject` repetitions of every *other* subject
(zero-effort impostor — typing normally, not attempting to mimic anyone),
matching Killourhy & Maxion's own protocol. Metrics are macro-averaged
across subjects, the standard way this literature reports a single number.

**The real-CSV feature mapping is documented, not hidden.** The CMU
dataset's raw `H.*`/`DD.*`/`UD.*` timing columns don't line up 1:1 with
`KeystrokeFeatureExtractor`'s 14 production features (that extractor was
built for live, variable-length capture; CMU rows are one fixed 11-key
password each). `datasets._row_to_feature_dict` derives the closest honest
analogue for each production feature name (e.g. mean/std of `H.*` for
`mean_hold_time`/`std_hold_time`) and leaves features the dataset has no
basis for (`error_rate`, pause statistics) at their documented default of
`0.0`, rather than fabricating values. This is the one approximation in an
otherwise faithful reuse of production code, and it's called out at the top
of `datasets.py` for anyone reading the results later.

**EER via linear interpolation, not just "closest grid point."** Sampling
201 thresholds and picking the closest FAR≈FRR point would round the EER to
whatever the grid resolution allows. `equal_error_rate` instead finds the
bracketing pair of sampled thresholds where `FAR - FRR` changes sign and
linearly interpolates the true crossing point, falling back to the closest
sampled point only in degenerate cases (e.g. FAR and FRR never cross in
range, which can happen with very small test sets).

**Datasets are ephemeral, in-memory, keyed by an opaque ID.** An uploaded
CSV is parsed once and cached in a process-local dict (`_DATASET_STORE`),
not written to `FeatureVectorRepository` or any other Module 1 table —
benchmark data isn't user data and shouldn't be persisted alongside it.
This means uploaded datasets don't survive a process restart, which is an
accepted tradeoff for a research/benchmarking tool.

**Synthetic generator uses the real feature schema.** `generate_synthetic_dataset`
defaults its feature space to `FeatureExtractionPipeline.feature_names_for(Modality.KEYSTROKE)`
— the exact same column ordering the production pipeline produces — so the
matrix shape `EvaluationService` exercises is identical whether the data
came from a CSV or was generated in-process. A `separation` parameter
controls how distinguishable synthetic subjects are, which is what the
metrics-sanity tests use to confirm EER moves in the expected direction
(higher separation -> lower EER) rather than only ever running against
data whose ground truth is unknown.

## Integration steps (not yet wired into `create_app()`)

1. Add `python-multipart` to `backend/requirements.txt` (required by FastAPI's `UploadFile`).
2. In `app/api/main.py`:
   ```python
   from app.api.routers import auth, enrollment, evaluation, identification, models, users
   ...
   app.include_router(evaluation.router)
   ```

## Verified

- Static: all files compile (`py_compile`) and every `app.*` import resolves
  to a real module/name in the combined Module 1–5 tree.
- Not yet run: `pytest` requires SQLAlchemy/FastAPI/scikit-learn etc., which
  aren't installable in the sandbox this module was built in (no network
  egress). Run the 25 new tests locally with:
  ```
  pytest backend/tests/test_evaluation_metrics.py backend/tests/test_evaluation_datasets.py backend/tests/test_evaluator.py backend/tests/test_api_evaluation.py -v
  ```

## Next module

None planned — this closes out the spec's evaluation requirement. A future
extension would be a small CLI (`scripts/run_benchmark.py`) so the same
evaluation can be scripted outside the API for CI regression checks.
