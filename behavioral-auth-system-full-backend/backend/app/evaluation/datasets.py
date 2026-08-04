"""
Offline evaluation dataset loaders.

Two sources, both normalized to the same `SubjectDataset` shape so
`EvaluationService` never has to know which one it's looking at:

1. `load_cmu_keystroke_csv` — a REAL public benchmark, in the column format
   used by the CMU Keystroke Dynamics Benchmark Dataset (Killourhy & Maxion,
   2009) and the similarly-shaped GREYC keystroke exports: one row per typed
   password repetition, with per-keystroke `H.*` (hold), `DD.*` (down-down
   digraph latency) and `UD.*` (up-down digraph latency) timing columns.

2. `generate_synthetic_dataset` — a synthetic generator for exercising the
   evaluation pipeline (and CI) without needing the real file on disk, and
   for sanity-checking that the metrics code behaves correctly against
   ground truth we control (well-separated subjects should score near-zero
   EER; heavily-overlapping subjects should score near 0.5 EER).

IMPORTANT MAPPING NOTE (real dataset only): the CMU dataset's raw columns
don't line up 1:1 with this system's own `KeystrokeFeatureExtractor` schema
(app.features.keystroke), because that extractor was designed for live,
variable-length typing capture, not a fixed 11-character password typed in
isolation. `_row_to_feature_dict` below derives the closest honest analogue
for each of the 14 production feature names from the available H/DD/UD
columns (e.g. mean/std of the H.* columns for mean_hold_time/std_hold_time).
Features the raw dataset has no basis for (error_rate, pause statistics) are
left at 0.0. This is documented here rather than hidden, since it's the one
approximation in an otherwise faithful reuse of the production model code.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

import numpy as np

from app.db.models.enums import Modality
from app.features.pipeline import FeatureExtractionPipeline

# Matches KeystrokeFeatureExtractor.BURST_THRESHOLD_SECONDS (app.features.keystroke)
# — kept as a local constant so this module has no import-time coupling to
# extractor internals, only to the public FEATURE_NAMES schema.
_BURST_THRESHOLD_SECONDS = 0.12


@dataclass
class SubjectDataset:
    """One subject's train/test split, ready to hand to a `BaseAnomalyModel`."""

    subject_id: str
    feature_names: tuple[str, ...]
    train: list[dict[str, float]]
    test_genuine: list[dict[str, float]]
    test_impostor: list[dict[str, float]]

    def to_matrix(self, feature_dicts: list[dict[str, float]]) -> np.ndarray:
        rows = [[d.get(name, 0.0) for name in self.feature_names] for d in feature_dicts]
        return np.asarray(rows, dtype=np.float64)


@dataclass
class DatasetSummary:
    source: str
    n_subjects: int
    samples_per_subject: dict[str, int]
    feature_names: tuple[str, ...]
    warnings: list[str] = field(default_factory=list)


# --------------------------------------------------------------------- #
# Real CMU-format CSV loader
# --------------------------------------------------------------------- #
def _row_to_feature_dict(row: dict[str, str], feature_names: tuple[str, ...]) -> dict[str, float]:
    h_vals = np.array([float(v) for k, v in row.items() if k.startswith("H.")])
    dd_vals = np.array([float(v) for k, v in row.items() if k.startswith("DD.")])
    ud_vals = np.array([float(v) for k, v in row.items() if k.startswith("UD.")])

    features: dict[str, float] = {name: 0.0 for name in feature_names}

    if h_vals.size:
        features["mean_hold_time"] = float(np.mean(h_vals))
        features["std_hold_time"] = float(np.std(h_vals))
        features["keydown_count"] = float(h_vals.size)
    if dd_vals.size:
        features["mean_digraph_latency"] = float(np.mean(dd_vals))
        features["std_digraph_latency"] = float(np.std(dd_vals))
        features["typing_rhythm_std"] = float(np.std(dd_vals))
        features["burst_ratio"] = float(np.mean(dd_vals < _BURST_THRESHOLD_SECONDS))
    if dd_vals.size >= 2:
        trigraphs = dd_vals[:-1] + dd_vals[1:]
        features["mean_trigraph_latency"] = float(np.mean(trigraphs))
    if ud_vals.size:
        features["mean_flight_time"] = float(np.mean(ud_vals))
        features["std_flight_time"] = float(np.std(ud_vals))
    if h_vals.size and dd_vals.size:
        total_time = float(np.sum(dd_vals) + h_vals[-1])
        if total_time > 0:
            features["typing_speed_cpm"] = (h_vals.size / total_time) * 60.0

    return features


def load_cmu_keystroke_csv(
    file_content: bytes | str,
    train_fraction: float = 0.5,
    impostor_reps_per_subject: int = 5,
) -> tuple[dict[str, SubjectDataset], DatasetSummary]:
    """
    Parse a CMU-format keystroke CSV (columns: subject[, sessionIndex, rep],
    plus any H.*/DD.*/UD.* timing columns) into per-subject train/test splits.

    Protocol (matches the convention used in the source literature):
    - Each subject's own repetitions, in file order, are split
      `train_fraction` / `1 - train_fraction` into a training set and a
      held-out genuine test set.
    - Impostor test samples for subject S are the first
      `impostor_reps_per_subject` repetitions of every *other* subject.
    """
    text = file_content.decode("utf-8") if isinstance(file_content, bytes) else file_content
    reader = csv.DictReader(io.StringIO(text))
    fieldnames = reader.fieldnames or []

    subject_col = next((c for c in fieldnames if c.strip().lower() == "subject"), None)
    if subject_col is None:
        raise ValueError(
            "CSV has no 'subject' column. Expected CMU-format columns: "
            "subject[, sessionIndex, rep], H.*, DD.*, UD.*"
        )
    timing_cols = [c for c in fieldnames if c.startswith(("H.", "DD.", "UD."))]
    if not timing_cols:
        raise ValueError("CSV has no H./DD./UD. timing columns to derive features from.")

    feature_names = FeatureExtractionPipeline.feature_names_for(Modality.KEYSTROKE)

    rows_by_subject: dict[str, list[dict[str, float]]] = {}
    for row in reader:
        subject_id = row[subject_col]
        rows_by_subject.setdefault(subject_id, []).append(
            _row_to_feature_dict(row, feature_names)
        )

    warnings: list[str] = []
    subject_ids = sorted(rows_by_subject)
    if len(subject_ids) < 2:
        warnings.append(
            "Fewer than 2 subjects found — impostor test sets will be empty and "
            "FAR/ROC-AUC cannot be computed."
        )

    datasets: dict[str, SubjectDataset] = {}
    for subject_id in subject_ids:
        reps = rows_by_subject[subject_id]
        split_idx = max(1, int(len(reps) * train_fraction))
        train_rows = reps[:split_idx]
        test_genuine_rows = reps[split_idx:]
        if not test_genuine_rows:
            warnings.append(f"Subject {subject_id}: no repetitions left for genuine testing.")

        impostor_rows: list[dict[str, float]] = []
        for other_id in subject_ids:
            if other_id == subject_id:
                continue
            impostor_rows.extend(rows_by_subject[other_id][:impostor_reps_per_subject])

        datasets[subject_id] = SubjectDataset(
            subject_id=subject_id,
            feature_names=feature_names,
            train=train_rows,
            test_genuine=test_genuine_rows,
            test_impostor=impostor_rows,
        )

    summary = DatasetSummary(
        source="cmu_keystroke_csv",
        n_subjects=len(subject_ids),
        samples_per_subject={sid: len(rows_by_subject[sid]) for sid in subject_ids},
        feature_names=feature_names,
        warnings=warnings,
    )
    return datasets, summary


# --------------------------------------------------------------------- #
# Synthetic generator
# --------------------------------------------------------------------- #
def generate_synthetic_dataset(
    n_subjects: int = 20,
    samples_per_subject: int = 40,
    train_fraction: float = 0.5,
    impostor_reps_per_subject: int = 5,
    feature_names: tuple[str, ...] | None = None,
    separation: float = 1.5,
    noise_std: float = 1.0,
    random_state: int = 42,
) -> tuple[dict[str, SubjectDataset], DatasetSummary]:
    """
    Generate `n_subjects` synthetic behavioral profiles in the same feature
    space the production keystroke model trains on (`feature_names` defaults
    to `KeystrokeFeatureExtractor.FEATURE_NAMES` via the real pipeline, so
    this exercises the exact same matrix shape the app would produce).

    Each subject's samples are drawn from N(mu_s, noise_std) where the
    per-subject means mu_s are themselves spread `separation` apart in
    feature space — a smaller `separation` simulates subjects who behave
    more similarly to one another (harder to tell apart, higher expected
    EER), which is useful for checking the metrics code responds sensibly
    to a known difficulty knob rather than only ever seeing real data.

    Impostor test samples for subject S are drawn the same way as the real
    loader: other subjects' own genuine samples (zero-effort impostor, the
    standard assumption in this literature — an impostor typing normally,
    not attempting to mimic anyone).
    """
    rng = np.random.default_rng(random_state)
    names = feature_names or FeatureExtractionPipeline.feature_names_for(Modality.KEYSTROKE)
    n_features = len(names)

    subject_ids = [f"synthetic_{i:03d}" for i in range(n_subjects)]
    subject_means = rng.normal(loc=0.0, scale=separation, size=(n_subjects, n_features))

    rows_by_subject: dict[str, list[dict[str, float]]] = {}
    for idx, subject_id in enumerate(subject_ids):
        samples = rng.normal(
            loc=subject_means[idx], scale=noise_std, size=(samples_per_subject, n_features)
        )
        rows_by_subject[subject_id] = [
            dict(zip(names, row.tolist())) for row in samples
        ]

    datasets: dict[str, SubjectDataset] = {}
    for subject_id in subject_ids:
        reps = rows_by_subject[subject_id]
        split_idx = max(1, int(len(reps) * train_fraction))
        train_rows = reps[:split_idx]
        test_genuine_rows = reps[split_idx:]

        impostor_rows: list[dict[str, float]] = []
        for other_id in subject_ids:
            if other_id == subject_id:
                continue
            impostor_rows.extend(rows_by_subject[other_id][:impostor_reps_per_subject])

        datasets[subject_id] = SubjectDataset(
            subject_id=subject_id,
            feature_names=names,
            train=train_rows,
            test_genuine=test_genuine_rows,
            test_impostor=impostor_rows,
        )

    summary = DatasetSummary(
        source="synthetic",
        n_subjects=n_subjects,
        samples_per_subject={sid: samples_per_subject for sid in subject_ids},
        feature_names=names,
        warnings=[],
    )
    return datasets, summary
