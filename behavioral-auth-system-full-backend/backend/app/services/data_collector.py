"""
Data Collector.

Owns the ONLY in-memory buffer of raw behavioral events in the system. Per
the DATA STORAGE STRATEGY: raw events live here, in memory, only for the
configured processing window — they are never written to the database
directly. Every call to `ingest_and_extract()` both feeds the
`FeatureExtractionPipeline` and prunes anything older than the pipeline's
largest configured window, so memory use is bounded regardless of how long
a session runs.

This class is intentionally stateful (module-level buffers keyed by
session_id) because it models a real constraint: raw events must accumulate
across multiple small API calls (Electron posts a batch every few seconds)
before there's enough data to extract a meaningful window of features.
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict

from app.core.config import get_settings
from app.db.models.enums import FeatureVectorSource
from app.features.pipeline import ExtractedFeatureVector, FeatureExtractionPipeline
from app.schemas.events import RawEvent


class DataCollector:
    """Buffers raw events per (user, session) and drives feature extraction over them."""

    def __init__(self, pipeline: FeatureExtractionPipeline | None = None) -> None:
        self.pipeline = pipeline or FeatureExtractionPipeline()
        self._buffers: dict[tuple[int, str], list[RawEvent]] = defaultdict(list)

    def ingest_and_extract(
        self,
        user_id: int,
        session_id: str,
        events: list[RawEvent],
        window_end: dt.datetime | None = None,
        source: FeatureVectorSource = FeatureVectorSource.LIVE,
    ) -> list[ExtractedFeatureVector]:
        """
        Append `events` to this (user, session) buffer, run feature extraction
        across all configured rolling windows ending at `window_end`
        (defaulting to the latest event timestamp), then prune stale events.
        """
        key = (user_id, session_id)
        buffer = self._buffers[key]
        buffer.extend(events)
        buffer.sort(key=lambda e: e.timestamp)

        if not buffer:
            return []

        effective_window_end = window_end or buffer[-1].timestamp

        extracted = self.pipeline.run(
            user_id=user_id,
            events=buffer,
            window_end=effective_window_end,
            source=source,
        )

        self._prune(key, effective_window_end)
        return extracted

    def _prune(self, key: tuple[int, str], reference_time: dt.datetime) -> None:
        """
        Discard buffered events older than the retention cutoff, unless
        Research Mode is enabled with a retention policy that calls for
        keeping them (handled separately by the research archival path —
        this buffer's job is strictly the live processing window).
        """
        settings = get_settings()
        if settings.research_mode_enabled:
            # Research Mode may want a longer-lived buffer for offline
            # analysis; the archival decision itself happens in the service
            # layer that reads from here, not by growing this buffer forever.
            max_window = max(
                settings.raw_event_processing_window_seconds,
                max(self.pipeline.window_sizes_seconds, default=0),
            )
        else:
            max_window = max(self.pipeline.window_sizes_seconds, default=0)

        cutoff = reference_time - dt.timedelta(seconds=max_window)
        buffer = self._buffers.get(key, [])
        self._buffers[key] = [e for e in buffer if e.timestamp >= cutoff]

    def buffered_count(self, user_id: int, session_id: str) -> int:
        """Primarily for testing/observability."""
        return len(self._buffers.get((user_id, session_id), []))

    def clear_session(self, user_id: int, session_id: str) -> None:
        self._buffers.pop((user_id, session_id), None)
