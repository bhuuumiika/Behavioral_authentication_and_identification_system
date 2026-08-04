# Performance & Resource Budget

This system is designed to run continuously, in the background, on **ordinary
Windows machines already in use for other work** — a school lab PC, a shared
library terminal, a normal office desktop. It is explicitly NOT designed
around server-class or GPU hardware. Every architectural choice below is
made with a "would this annoy someone trying to write an essay on a 5-year-old
laptop" test in mind.

## Target hardware baseline

The budget below assumes the *minimum* realistic shared-lab machine:

- CPU: 4-core, low-to-mid range (e.g. Intel i3/i5 8th gen or equivalent)
- RAM: 8 GB total system memory
- Disk: standard SSD (not NVMe required)
- No dedicated GPU assumed or required

## Resource targets

| Resource | Target | Rationale |
|---|---|---|
| Background CPU usage (steady state) | < 2-3% average, brief spikes < 15% during a scoring tick | The auth loop runs a lightweight scoring pass every few seconds, not continuously |
| RAM footprint (Python backend) | < 150 MB resident | SQLite + a handful of small in-memory Isolation Forest objects, no large tensors |
| RAM footprint (Electron shell) | < 250 MB | Comparable to a single browser tab; standard Electron overhead |
| Disk usage (per enrolled user) | < 5 MB | Feature vectors + a few small joblib model files (50-500 KB each) per modality |
| SQLite database growth | Bounded by retention policy | Feature vectors, not raw events, are the default persisted artifact — this is what keeps growth linear and small rather than unbounded |
| Model training time | < 2 seconds per (user, modality) | Isolation Forest on a few hundred/thousand low-dimensional feature vectors is fast; no GPU needed |
| Model scoring time (one tick) | < 50 ms across all modalities combined | Small models, small feature vectors, no network round-trip |
| Startup time (service) | < 3 seconds | No heavyweight model loading (no LSTM/Transformer weights) by default |

## Why this stays true as the project grows

- **No deep learning in the default path.** Isolation Forest + closed-form statistics are the only models actually running. LSTM/Autoencoder/Transformer/Siamese options mentioned in the spec are explicitly future-optional, behind the `BaseAnomalyModel` interface — nothing forces the system onto that path, and nothing in today's code depends on them.
- **One tiny model per user per modality**, not one shared giant model. Model size scales with *number of features* (tens), not with dataset size or number of users, so adding more enrolled users doesn't make any single model bigger — it just adds more small, independent files.
- **Feature vectors, not raw events, are what's persisted.** A raw keystroke/mouse event stream over a full session could be large; a feature vector computed every 15-120 seconds is a few dozen floats. This is a >100x reduction in what actually touches disk, by design (see `docs/DB_SCHEMA.md`).
- **Rolling windows discard raw data automatically.** Raw events live in memory only for the configurable processing window (30-120s default) unless Research Mode is explicitly turned on — so memory use doesn't grow with session length.
- **Asynchronous, interval-based processing**, not per-keystroke inference. The authentication loop (built in a later module) ticks on a fixed interval rather than reacting to every single raw event, which is what keeps steady-state CPU low.

## What we will verify once the pipeline is fully wired up

- End-to-end timing benchmark: raw event batch → feature extraction → model scoring → risk decision, measured on a representative event volume.
- A soak test (multi-hour continuous run) tracking RSS memory over time to catch leaks early, before packaging as a Windows service.
- Startup-to-ready timing for both the Python backend and the Electron shell.

These will be added here as concrete measured numbers once the authentication engine module (which drives the full pipeline end-to-end) is built, rather than left as unverified targets.
