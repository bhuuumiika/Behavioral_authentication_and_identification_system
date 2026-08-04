"""Session context feature extraction."""
from __future__ import annotations

import math
from typing import Sequence

from app.features.base import FeatureExtractor, FeatureWindow
from app.schemas.events import SessionContextEvent


class SessionContextFeatureExtractor(FeatureExtractor):
    FEATURE_NAMES = (
        "active_duration_seconds",
        "idle_duration_seconds",
        "interruption_count",
        "time_of_day_sin",
        "time_of_day_cos",
        "day_of_week_sin",
        "day_of_week_cos",
    )

    def extract(
        self, events: Sequence[SessionContextEvent], window: FeatureWindow
    ) -> dict[str, float]:
        ordered = sorted(events, key=lambda e: e.timestamp)

        idle_starts = [e for e in ordered if e.event_type == "idle_start"]
        idle_ends = [e for e in ordered if e.event_type == "idle_end"]
        idle_duration = sum(
            max((end.timestamp - start.timestamp).total_seconds(), 0.0)
            for start, end in zip(idle_starts, idle_ends)
        )

        window_duration = max(window.size_seconds, 0)
        active_duration = max(window_duration - idle_duration, 0.0)

        interruption_count = sum(1 for e in ordered if e.event_type == "interruption")

        # Cyclical encodings so "23:59" and "00:01" are numerically close,
        # and Sunday/Monday wrap correctly for the model.
        seconds_in_day = (
            window.start.hour * 3600 + window.start.minute * 60 + window.start.second
        )
        time_fraction = seconds_in_day / 86400.0
        day_fraction = window.start.weekday() / 7.0

        return self.fill_missing(
            {
                "active_duration_seconds": active_duration,
                "idle_duration_seconds": idle_duration,
                "interruption_count": float(interruption_count),
                "time_of_day_sin": math.sin(2 * math.pi * time_fraction),
                "time_of_day_cos": math.cos(2 * math.pi * time_fraction),
                "day_of_week_sin": math.sin(2 * math.pi * day_fraction),
                "day_of_week_cos": math.cos(2 * math.pi * day_fraction),
            }
        )
