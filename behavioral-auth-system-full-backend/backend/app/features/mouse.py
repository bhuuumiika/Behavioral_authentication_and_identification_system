"""Mouse dynamics feature extraction."""
from __future__ import annotations

import math
from typing import Sequence

from app.features.base import FeatureExtractor, FeatureWindow
from app.schemas.events import MouseEvent, MouseEventType

IDLE_GAP_THRESHOLD_SECONDS = 2.0
# 8-way compass bins for movement-angle entropy
ANGLE_BIN_COUNT = 8


class MouseFeatureExtractor(FeatureExtractor):
    FEATURE_NAMES = (
        "mean_velocity",
        "std_velocity",
        "mean_acceleration",
        "std_acceleration",
        "mean_curvature",
        "total_distance",
        "mean_click_interval",
        "click_count",
        "mean_drag_duration",
        "drag_count",
        "mean_scroll_delta",
        "scroll_count",
        "idle_time_ratio",
        "movement_entropy",
        "move_event_count",
    )

    def extract(self, events: Sequence[MouseEvent], window: FeatureWindow) -> dict[str, float]:
        ordered = sorted(events, key=lambda e: e.timestamp)
        moves = [e for e in ordered if e.event_type == MouseEventType.MOVE]

        features: dict[str, float] = {"move_event_count": float(len(moves))}

        velocities: list[float] = []
        angles: list[float] = []
        total_distance = 0.0
        idle_seconds = 0.0

        for prev, curr in zip(moves, moves[1:]):
            dt_s = (curr.timestamp - prev.timestamp).total_seconds()
            if dt_s <= 0:
                continue
            dx, dy = curr.x - prev.x, curr.y - prev.y
            distance = math.hypot(dx, dy)
            total_distance += distance
            velocities.append(distance / dt_s)
            if distance > 0:
                angles.append(math.atan2(dy, dx))
            if dt_s > IDLE_GAP_THRESHOLD_SECONDS:
                idle_seconds += dt_s

        if velocities:
            features["mean_velocity"] = self._mean(velocities)
            features["std_velocity"] = self._stdev(velocities)

        accelerations = [
            (v2 - v1) for v1, v2 in zip(velocities, velocities[1:])
        ]
        if accelerations:
            features["mean_acceleration"] = self._mean(accelerations)
            features["std_acceleration"] = self._stdev(accelerations)

        if len(angles) > 1:
            angle_deltas = [
                abs(self._angle_diff(a1, a2)) for a1, a2 in zip(angles, angles[1:])
            ]
            features["mean_curvature"] = self._mean(angle_deltas)
            features["movement_entropy"] = self._angle_entropy(angles)

        features["total_distance"] = total_distance

        # --- Clicks ---
        click_downs = [
            e for e in ordered if e.event_type == MouseEventType.CLICK_DOWN
        ]
        if len(click_downs) > 1:
            intervals = [
                (b.timestamp - a.timestamp).total_seconds()
                for a, b in zip(click_downs, click_downs[1:])
            ]
            features["mean_click_interval"] = self._mean(intervals)
        features["click_count"] = float(len(click_downs))

        # --- Drags ---
        drag_starts = [e for e in ordered if e.event_type == MouseEventType.DRAG_START]
        drag_ends = [e for e in ordered if e.event_type == MouseEventType.DRAG_END]
        drag_durations = [
            (end.timestamp - start.timestamp).total_seconds()
            for start, end in zip(drag_starts, drag_ends)
            if (end.timestamp - start.timestamp).total_seconds() >= 0
        ]
        if drag_durations:
            features["mean_drag_duration"] = self._mean(drag_durations)
        features["drag_count"] = float(len(drag_durations))

        # --- Scroll ---
        scrolls = [e for e in ordered if e.event_type == MouseEventType.SCROLL]
        if scrolls:
            deltas = [abs(e.scroll_delta) for e in scrolls if e.scroll_delta is not None]
            if deltas:
                features["mean_scroll_delta"] = self._mean(deltas)
        features["scroll_count"] = float(len(scrolls))

        # --- Idle ratio ---
        if window.size_seconds > 0:
            features["idle_time_ratio"] = min(idle_seconds / window.size_seconds, 1.0)

        return self.fill_missing(features)

    @staticmethod
    def _angle_diff(a1: float, a2: float) -> float:
        """Smallest signed angular difference between two angles (radians)."""
        diff = a2 - a1
        return (diff + math.pi) % (2 * math.pi) - math.pi

    def _angle_entropy(self, angles: Sequence[float]) -> float:
        bins = [0] * ANGLE_BIN_COUNT
        bin_width = 2 * math.pi / ANGLE_BIN_COUNT
        for angle in angles:
            normalized = (angle + math.pi) % (2 * math.pi)
            idx = min(int(normalized / bin_width), ANGLE_BIN_COUNT - 1)
            bins[idx] += 1
        return self._entropy(bins)
