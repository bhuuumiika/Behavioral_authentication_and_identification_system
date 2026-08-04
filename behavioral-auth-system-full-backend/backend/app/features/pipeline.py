"""
Feature extraction pipeline.

This is the Context in the Strategy pattern formed with `FeatureExtractor`
subclasses: it holds a registry of {modality: extractor} and doesn't know
the internals of any one modality's feature computation.

Responsibilities:
- Group a heterogeneous batch of raw events by modality.
- Apply MULTIPLE rolling window sizes (per spec: "Support multiple window
  sizes") to the same event batch, producing one feature vector per
  (modality, window size) combination.
- Normalize output vectors to a stable, ordered numeric array via each
  extractor's `FEATURE_NAMES` schema — this is what `Normalizer` and the ML
  layer consume.
- Hand results back as plain dicts shaped for `FeatureVectorRepository.create()`,
  keeping this module free of any database/session dependency (it's called
  by a service layer that owns persistence).
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from app.core.config import get_settings
from app.db.models.enums import FeatureVectorSource, Modality
from app.features.application_usage import ApplicationUsageFeatureExtractor
from app.features.base import FeatureExtractor, FeatureWindow
from app.features.gui_interaction import GuiInteractionFeatureExtractor
from app.features.keystroke import KeystrokeFeatureExtractor
from app.features.mouse import MouseFeatureExtractor
from app.features.session_context import SessionContextFeatureExtractor
from app.schemas.events import (
    ApplicationUsageEvent,
    BaseEvent,
    GuiInteractionEvent,
    KeystrokeEvent,
    MouseEvent,
    SessionContextEvent,
)

# Maps each raw event's `modality` literal to (Modality enum, event class, extractor).
_MODALITY_REGISTRY: dict[str, tuple[Modality, type[BaseEvent], FeatureExtractor]] = {
    "keystroke": (Modality.KEYSTROKE, KeystrokeEvent, KeystrokeFeatureExtractor()),
    "mouse": (Modality.MOUSE, MouseEvent, MouseFeatureExtractor()),
    "application_usage": (
        Modality.APPLICATION_USAGE,
        ApplicationUsageEvent,
        ApplicationUsageFeatureExtractor(),
    ),
    "gui_interaction": (
        Modality.GUI_INTERACTION,
        GuiInteractionEvent,
        GuiInteractionFeatureExtractor(),
    ),
    "session_context": (
        Modality.SESSION_CONTEXT,
        SessionContextEvent,
        SessionContextFeatureExtractor(),
    ),
}


@dataclass(frozen=True)
class ExtractedFeatureVector:
    """A single extraction result, shaped 1:1 with `FeatureVectorRepository.create()` kwargs."""

    user_id: int
    modality: Modality
    window_start: dt.datetime
    window_end: dt.datetime
    window_size_seconds: int
    features: dict[str, float]
    source: FeatureVectorSource = FeatureVectorSource.LIVE


class FeatureExtractionPipeline:
    """Turns a raw event batch into extracted feature vectors across all modalities and window sizes."""

    def __init__(self, window_sizes_seconds: tuple[int, ...] | None = None) -> None:
        self.window_sizes_seconds = window_sizes_seconds or get_settings().rolling_window_sizes_seconds

    def run(
        self,
        user_id: int,
        events: list[BaseEvent],
        window_end: dt.datetime,
        source: FeatureVectorSource = FeatureVectorSource.LIVE,
    ) -> list[ExtractedFeatureVector]:
        """
        Extract feature vectors for every modality present in `events`, at
        every configured rolling window size ending at `window_end`.

        Events outside the largest configured window are irrelevant to this
        call and may safely have already been discarded upstream (per the
        raw-event retention policy).
        """
        results: list[ExtractedFeatureVector] = []

        events_by_modality: dict[str, list[BaseEvent]] = {}
        for event in events:
            events_by_modality.setdefault(event.modality, []).append(event)  # type: ignore[attr-defined]

        for modality_key, modality_events in events_by_modality.items():
            registry_entry = _MODALITY_REGISTRY.get(modality_key)
            if registry_entry is None:
                continue
            modality_enum, _, extractor = registry_entry

            for window_size in self.window_sizes_seconds:
                window_start = window_end - dt.timedelta(seconds=window_size)
                window = FeatureWindow(start=window_start, end=window_end, size_seconds=window_size)

                windowed_events = [
                    e for e in modality_events if window_start <= e.timestamp <= window_end
                ]
                if not windowed_events:
                    continue

                feature_dict = extractor.extract(windowed_events, window)
                results.append(
                    ExtractedFeatureVector(
                        user_id=user_id,
                        modality=modality_enum,
                        window_start=window_start,
                        window_end=window_end,
                        window_size_seconds=window_size,
                        features=feature_dict,
                        source=source,
                    )
                )

        return results

    @staticmethod
    def feature_names_for(modality: Modality) -> tuple[str, ...]:
        """The ordered feature schema for a given modality — used by the ML layer
        to convert dicts to numpy arrays with a stable column order."""
        for _, (modality_enum, _, extractor) in _MODALITY_REGISTRY.items():
            if modality_enum == modality:
                return tuple(extractor.FEATURE_NAMES)
        raise ValueError(f"No extractor registered for modality {modality}")
