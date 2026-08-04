"""Application usage feature extraction."""
from __future__ import annotations

from typing import Sequence

from app.features.base import FeatureExtractor, FeatureWindow
from app.schemas.events import ApplicationUsageEvent


class ApplicationUsageFeatureExtractor(FeatureExtractor):
    FEATURE_NAMES = (
        "app_switch_count",
        "switches_per_minute",
        "mean_time_per_app",
        "std_time_per_app",
        "unique_app_count",
        "app_usage_entropy",
        "dominant_app_ratio",
    )

    def extract(
        self, events: Sequence[ApplicationUsageEvent], window: FeatureWindow
    ) -> dict[str, float]:
        gains = sorted(
            (e for e in events if e.event_type == "foreground_gain"),
            key=lambda e: e.timestamp,
        )
        if not gains:
            return self.fill_missing({})

        features: dict[str, float] = {}

        # A "switch" is any foreground_gain to an app different from the one before it.
        switches = sum(
            1 for a, b in zip(gains, gains[1:]) if a.application_name != b.application_name
        )
        features["app_switch_count"] = float(switches)
        if window.size_seconds > 0:
            features["switches_per_minute"] = switches / (window.size_seconds / 60.0)

        # Time spent per app: duration until the next gain event (or window end for the last).
        durations_by_app: dict[str, float] = {}
        for i, gain in enumerate(gains):
            end_time = gains[i + 1].timestamp if i + 1 < len(gains) else window.end
            duration = max((end_time - gain.timestamp).total_seconds(), 0.0)
            durations_by_app[gain.application_name] = (
                durations_by_app.get(gain.application_name, 0.0) + duration
            )

        per_app_durations = list(durations_by_app.values())
        if per_app_durations:
            features["mean_time_per_app"] = self._mean(per_app_durations)
            features["std_time_per_app"] = self._stdev(per_app_durations)
            features["unique_app_count"] = float(len(durations_by_app))

            total = sum(per_app_durations)
            if total > 0:
                # Entropy over the *time-share* distribution across apps (usage sequence diversity).
                weights = [int((d / total) * 1000) for d in per_app_durations]
                features["app_usage_entropy"] = self._entropy(weights)
                features["dominant_app_ratio"] = max(per_app_durations) / total

        return self.fill_missing(features)
