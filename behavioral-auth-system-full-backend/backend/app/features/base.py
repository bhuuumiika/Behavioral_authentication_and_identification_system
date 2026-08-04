"""
Feature extractor abstraction.

Each modality (keystroke, mouse, application usage, GUI interaction, session
context) gets one `FeatureExtractor` implementation. `FeatureExtractionPipeline`
(in pipeline.py) is the Context in this Strategy pattern: it doesn't know
*how* keystroke features differ from mouse features, it just calls
`extract(events, window)` on whichever extractor matches the modality of the
events it's holding.

Design contract every extractor must satisfy:
- `extract()` NEVER raises on sparse/empty input — it returns whatever
  features can legitimately be computed and lets `FEATURE_NAMES` combined
  with `fill_missing()` handle the rest. A user who didn't scroll during a
  window doesn't get an exception; they get `scroll_event_count = 0` and
  NaN (later imputed) for scroll-derived rates.
- Every extractor declares `FEATURE_NAMES`: the ordered, versioned schema of
  feature names it produces. This is what lets `pipeline.py` turn a dict
  into a stable-order numpy array for the ML layer regardless of dict
  insertion order or missing keys.
"""
from __future__ import annotations

import datetime as dt
import math
from abc import ABC, abstractmethod
from typing import Sequence

from app.schemas.events import BaseEvent


class FeatureWindow:
    """A time window over which raw events are aggregated into one feature vector."""

    __slots__ = ("start", "end", "size_seconds")

    def __init__(self, start: dt.datetime, end: dt.datetime, size_seconds: int) -> None:
        self.start = start
        self.end = end
        self.size_seconds = size_seconds


class FeatureExtractor(ABC):
    """Base Strategy for turning a list of same-modality raw events into features."""

    #: Ordered list of every feature name this extractor can produce. Used to
    #: guarantee a stable vector shape even when some features can't be
    #: computed for a given window (e.g. too few events).
    FEATURE_NAMES: Sequence[str] = ()

    @abstractmethod
    def extract(self, events: Sequence[BaseEvent], window: FeatureWindow) -> dict[str, float]:
        """Return {feature_name: value}. Missing/uncomputable features are omitted
        (not set to 0) so the pipeline can distinguish 'no signal' from 'zero'."""
        raise NotImplementedError

    def fill_missing(self, features: dict[str, float]) -> dict[str, float]:
        """Fill any FEATURE_NAMES absent from `features` with 0.0 (neutral default)."""
        return {name: features.get(name, 0.0) for name in self.FEATURE_NAMES}

    # --- Shared numeric helpers used by multiple extractors ---
    @staticmethod
    def _mean(values: Sequence[float]) -> float:
        return sum(values) / len(values) if values else 0.0

    @staticmethod
    def _stdev(values: Sequence[float]) -> float:
        if len(values) < 2:
            return 0.0
        mean = FeatureExtractor._mean(values)
        variance = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
        return math.sqrt(variance)

    @staticmethod
    def _entropy(counts: Sequence[int]) -> float:
        """Shannon entropy (bits) of a discrete distribution given as counts."""
        total = sum(counts)
        if total == 0:
            return 0.0
        entropy = 0.0
        for c in counts:
            if c == 0:
                continue
            p = c / total
            entropy -= p * math.log2(p)
        return entropy
