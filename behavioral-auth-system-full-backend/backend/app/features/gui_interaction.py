"""
Widget / GUI interaction biometrics feature extraction.

This modality has by far the largest event-type vocabulary (see
`GuiInteractionEventType`). Rather than hand-writing a bespoke feature per
event type, this extractor:

1. Computes generic per-event-type frequency features for every type in the
   enum (so "toolbar usage frequency", "start menu usage", etc. all fall out
   of the same loop instead of 20+ near-duplicate code blocks).
2. Computes decision-time statistics (interaction latency) globally and for
   the "navigation-heavy" subset (menu/dropdown/context-menu/tab/window
   switch), since decision time is most meaningful there.
3. Builds the widget transition graph from the `widget_id` sequence and
   derives GUI traversal entropy — the strongest single behavioral signature
   in this modality, per the spec's emphasis on "widget transition graph"
   and "GUI traversal sequences".
4. Derives keyboard-vs-mouse preference from `input_device`.
"""
from __future__ import annotations

from typing import Sequence

from app.features.base import FeatureExtractor, FeatureWindow
from app.schemas.events import GuiInteractionEvent, GuiInteractionEventType

NAVIGATION_EVENT_TYPES = {
    GuiInteractionEventType.MENU_NAVIGATE,
    GuiInteractionEventType.DROPDOWN_OPEN,
    GuiInteractionEventType.DROPDOWN_SELECT,
    GuiInteractionEventType.CONTEXT_MENU_OPEN,
    GuiInteractionEventType.TAB_SWITCH,
    GuiInteractionEventType.WINDOW_SWITCH,
}


class GuiInteractionFeatureExtractor(FeatureExtractor):
    # Per-event-type frequency features, generated from the enum, plus the
    # aggregate/derived features computed below.
    FEATURE_NAMES = tuple(f"freq_{t.value}" for t in GuiInteractionEventType) + (
        "total_interaction_count",
        "mean_decision_time_ms",
        "std_decision_time_ms",
        "mean_navigation_decision_time_ms",
        "double_click_ratio",
        "right_click_ratio",
        "keyboard_interaction_ratio",
        "multi_monitor_usage_ratio",
        "widget_transition_entropy",
        "unique_widget_count",
        "navigation_efficiency",
    )

    def extract(
        self, events: Sequence[GuiInteractionEvent], window: FeatureWindow
    ) -> dict[str, float]:
        ordered = sorted(events, key=lambda e: e.timestamp)
        if not ordered:
            return self.fill_missing({})

        features: dict[str, float] = {"total_interaction_count": float(len(ordered))}

        # --- Per-event-type frequencies (rate per minute) ---
        minutes = max(window.size_seconds / 60.0, 1e-6)
        for event_type in GuiInteractionEventType:
            count = sum(1 for e in ordered if e.event_type == event_type)
            if count:
                features[f"freq_{event_type.value}"] = count / minutes

        # --- Decision time (interaction latency) ---
        decision_times = [e.decision_time_ms for e in ordered if e.decision_time_ms is not None]
        if decision_times:
            features["mean_decision_time_ms"] = self._mean(decision_times)
            features["std_decision_time_ms"] = self._stdev(decision_times)

        nav_decision_times = [
            e.decision_time_ms
            for e in ordered
            if e.event_type in NAVIGATION_EVENT_TYPES and e.decision_time_ms is not None
        ]
        if nav_decision_times:
            features["mean_navigation_decision_time_ms"] = self._mean(nav_decision_times)

        # --- Click behavior ratios ---
        click_like = [
            e
            for e in ordered
            if e.event_type
            in (
                GuiInteractionEventType.BUTTON_CLICK,
                GuiInteractionEventType.DOUBLE_CLICK,
                GuiInteractionEventType.RIGHT_CLICK,
            )
        ]
        if click_like:
            double_clicks = sum(1 for e in click_like if e.event_type == GuiInteractionEventType.DOUBLE_CLICK)
            right_clicks = sum(1 for e in click_like if e.event_type == GuiInteractionEventType.RIGHT_CLICK)
            features["double_click_ratio"] = double_clicks / len(click_like)
            features["right_click_ratio"] = right_clicks / len(click_like)

        # --- Input device preference ---
        keyboard_driven = sum(1 for e in ordered if e.input_device == "keyboard")
        features["keyboard_interaction_ratio"] = keyboard_driven / len(ordered)

        # --- Multi-monitor usage ---
        non_primary = sum(1 for e in ordered if e.monitor_index != 0)
        features["multi_monitor_usage_ratio"] = non_primary / len(ordered)

        # --- Widget transition graph -> entropy over transition pairs ---
        widget_sequence = [e.widget_id for e in ordered]
        features["unique_widget_count"] = float(len(set(widget_sequence)))
        if len(widget_sequence) > 1:
            transitions = list(zip(widget_sequence, widget_sequence[1:]))
            transition_counts: dict[tuple[str, str], int] = {}
            for t in transitions:
                transition_counts[t] = transition_counts.get(t, 0) + 1
            features["widget_transition_entropy"] = self._entropy(list(transition_counts.values()))

            # Navigation efficiency: ratio of unique transitions to total transitions.
            # A user retracing familiar paths (low ratio) navigates more
            # efficiently/habitually than one exploring unfamiliar UI (high ratio).
            features["navigation_efficiency"] = 1.0 - (
                len(transition_counts) / len(transitions)
            )

        return self.fill_missing(features)
