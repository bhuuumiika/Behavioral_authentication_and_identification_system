"""
Keystroke dynamics feature extraction.

Simplifying assumption (documented, standard for non-overlapping capture
prototypes): key events are paired sequentially — the Nth key_down is paired
with the Nth key_up — rather than matched by physical key identity. This
holds for the vast majority of normal typing (no key rollover) and avoids
needing to capture literal key identity, which would leak typed content.
"""
from __future__ import annotations

from typing import Sequence

from app.features.base import FeatureExtractor, FeatureWindow
from app.schemas.events import KeyEventType, KeystrokeEvent

# A gap between key_up and the next key_down longer than this is treated as
# a "pause" rather than ordinary inter-key flight time.
PAUSE_THRESHOLD_SECONDS = 1.0
# An inter-key-down interval shorter than this is treated as "burst" typing.
BURST_THRESHOLD_SECONDS = 0.12


class KeystrokeFeatureExtractor(FeatureExtractor):
    FEATURE_NAMES = (
        "mean_hold_time",
        "std_hold_time",
        "mean_flight_time",
        "std_flight_time",
        "mean_digraph_latency",
        "std_digraph_latency",
        "mean_trigraph_latency",
        "typing_speed_cpm",
        "typing_rhythm_std",
        "error_rate",
        "mean_pause_duration",
        "pause_count",
        "burst_ratio",
        "keydown_count",
    )

    def extract(self, events: Sequence[KeystrokeEvent], window: FeatureWindow) -> dict[str, float]:
        ordered = sorted(events, key=lambda e: e.timestamp)
        downs = [e for e in ordered if e.event_type == KeyEventType.KEY_DOWN]
        ups = [e for e in ordered if e.event_type == KeyEventType.KEY_UP]

        if not downs:
            return self.fill_missing({})

        features: dict[str, float] = {"keydown_count": float(len(downs))}

        # --- Hold time: paired key_down -> key_up (sequential pairing) ---
        hold_times = []
        for down, up in zip(downs, ups):
            dt_s = (up.timestamp - down.timestamp).total_seconds()
            if 0 <= dt_s <= 2.0:  # discard implausible pairs (missed events)
                hold_times.append(dt_s)
        if hold_times:
            features["mean_hold_time"] = self._mean(hold_times)
            features["std_hold_time"] = self._stdev(hold_times)

        # --- Flight time: key_up[i] -> key_down[i+1] ---
        flight_times = []
        pauses = []
        for up, next_down in zip(ups, downs[1:]):
            gap = (next_down.timestamp - up.timestamp).total_seconds()
            if gap < 0:
                continue
            if gap > PAUSE_THRESHOLD_SECONDS:
                pauses.append(gap)
            else:
                flight_times.append(gap)
        if flight_times:
            features["mean_flight_time"] = self._mean(flight_times)
            features["std_flight_time"] = self._stdev(flight_times)
        if pauses:
            features["mean_pause_duration"] = self._mean(pauses)
        features["pause_count"] = float(len(pauses))

        # --- Digraph / trigraph latency: key_down[i] -> key_down[i+1 / i+2] ---
        digraph_latencies = [
            (b.timestamp - a.timestamp).total_seconds() for a, b in zip(downs, downs[1:])
        ]
        digraph_latencies = [d for d in digraph_latencies if d >= 0]
        if digraph_latencies:
            features["mean_digraph_latency"] = self._mean(digraph_latencies)
            features["std_digraph_latency"] = self._stdev(digraph_latencies)

        trigraph_latencies = [
            (c.timestamp - a.timestamp).total_seconds() for a, c in zip(downs, downs[2:])
        ]
        trigraph_latencies = [d for d in trigraph_latencies if d >= 0]
        if trigraph_latencies:
            features["mean_trigraph_latency"] = self._mean(trigraph_latencies)

        # --- Typing speed (characters per minute) ---
        if window.size_seconds > 0:
            features["typing_speed_cpm"] = (len(downs) / window.size_seconds) * 60.0

        # --- Rhythm consistency: std of digraph latencies is a direct rhythm proxy ---
        if digraph_latencies:
            features["typing_rhythm_std"] = self._stdev(digraph_latencies)

        # --- Error rate ---
        error_count = sum(1 for e in downs if e.is_error_correction)
        features["error_rate"] = error_count / len(downs)

        # --- Burst typing ratio ---
        if digraph_latencies:
            burst_count = sum(1 for d in digraph_latencies if d < BURST_THRESHOLD_SECONDS)
            features["burst_ratio"] = burst_count / len(digraph_latencies)

        return self.fill_missing(features)
