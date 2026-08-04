from __future__ import annotations

import datetime as dt

from app.features.base import FeatureWindow
from app.features.gui_interaction import GuiInteractionFeatureExtractor
from app.schemas.events import GuiInteractionEvent, GuiInteractionEventType

USER_ID = 1
SESSION_ID = "sess-1"


def _event(
    t: dt.datetime,
    event_type: GuiInteractionEventType,
    widget_id: str = "widget.a",
    input_device: str = "mouse",
    monitor_index: int = 0,
    decision_time_ms: float | None = None,
) -> GuiInteractionEvent:
    return GuiInteractionEvent(
        user_id=USER_ID,
        session_id=SESSION_ID,
        timestamp=t,
        event_type=event_type,
        widget_id=widget_id,
        input_device=input_device,
        monitor_index=monitor_index,
        decision_time_ms=decision_time_ms,
    )


def _window(start: dt.datetime, seconds: int) -> FeatureWindow:
    return FeatureWindow(start=start, end=start + dt.timedelta(seconds=seconds), size_seconds=seconds)


def test_empty_input_returns_zeroed_schema():
    extractor = GuiInteractionFeatureExtractor()
    features = extractor.extract([], _window(dt.datetime(2026, 1, 1), 60))
    assert set(features.keys()) == set(extractor.FEATURE_NAMES)


def test_event_type_frequency_features_generated():
    extractor = GuiInteractionFeatureExtractor()
    base = dt.datetime(2026, 1, 1, 9, 0, 0)
    events = [_event(base, GuiInteractionEventType.BUTTON_CLICK) for _ in range(6)]
    features = extractor.extract(events, _window(base, 60))
    # 6 clicks in 60s window -> 6 per minute
    assert abs(features["freq_button_click"] - 6.0) < 1e-9
    assert features["total_interaction_count"] == 6.0


def test_double_click_and_right_click_ratios():
    extractor = GuiInteractionFeatureExtractor()
    base = dt.datetime(2026, 1, 1, 9, 0, 0)
    events = [
        _event(base, GuiInteractionEventType.BUTTON_CLICK),
        _event(base, GuiInteractionEventType.DOUBLE_CLICK),
        _event(base, GuiInteractionEventType.RIGHT_CLICK),
        _event(base, GuiInteractionEventType.BUTTON_CLICK),
    ]
    features = extractor.extract(events, _window(base, 60))
    assert abs(features["double_click_ratio"] - 0.25) < 1e-9
    assert abs(features["right_click_ratio"] - 0.25) < 1e-9


def test_keyboard_interaction_ratio():
    extractor = GuiInteractionFeatureExtractor()
    base = dt.datetime(2026, 1, 1, 9, 0, 0)
    events = [
        _event(base, GuiInteractionEventType.BUTTON_CLICK, input_device="mouse"),
        _event(base, GuiInteractionEventType.BUTTON_CLICK, input_device="keyboard"),
        _event(base, GuiInteractionEventType.BUTTON_CLICK, input_device="keyboard"),
    ]
    features = extractor.extract(events, _window(base, 60))
    assert abs(features["keyboard_interaction_ratio"] - (2 / 3)) < 1e-9


def test_widget_transition_entropy_zero_for_single_repeated_transition():
    extractor = GuiInteractionFeatureExtractor()
    base = dt.datetime(2026, 1, 1, 9, 0, 0)
    # Every consecutive pair is the identical transition (A -> A) -> zero entropy.
    widgets = ["A", "A", "A", "A"]
    events = [
        _event(base + dt.timedelta(seconds=i), GuiInteractionEventType.NAVIGATION, widget_id=w)
        for i, w in enumerate(widgets)
    ]
    features = extractor.extract(events, _window(base, 60))
    assert features["widget_transition_entropy"] == 0.0
    assert features["unique_widget_count"] == 1.0


def test_widget_transition_entropy_higher_for_varied_navigation():
    extractor = GuiInteractionFeatureExtractor()
    base = dt.datetime(2026, 1, 1, 9, 0, 0)
    widgets = ["A", "B", "C", "D", "E", "A"]  # mostly unique transitions
    events = [
        _event(base + dt.timedelta(seconds=i), GuiInteractionEventType.NAVIGATION, widget_id=w)
        for i, w in enumerate(widgets)
    ]
    features = extractor.extract(events, _window(base, 60))
    assert features["widget_transition_entropy"] > 0.0


def test_decision_time_statistics():
    extractor = GuiInteractionFeatureExtractor()
    base = dt.datetime(2026, 1, 1, 9, 0, 0)
    events = [
        _event(base, GuiInteractionEventType.MENU_NAVIGATE, decision_time_ms=200),
        _event(base, GuiInteractionEventType.MENU_NAVIGATE, decision_time_ms=400),
    ]
    features = extractor.extract(events, _window(base, 60))
    assert abs(features["mean_decision_time_ms"] - 300.0) < 1e-9
    assert abs(features["mean_navigation_decision_time_ms"] - 300.0) < 1e-9


def test_multi_monitor_usage_ratio():
    extractor = GuiInteractionFeatureExtractor()
    base = dt.datetime(2026, 1, 1, 9, 0, 0)
    events = [
        _event(base, GuiInteractionEventType.WINDOW_SWITCH, monitor_index=0),
        _event(base, GuiInteractionEventType.WINDOW_SWITCH, monitor_index=1),
    ]
    features = extractor.extract(events, _window(base, 60))
    assert abs(features["multi_monitor_usage_ratio"] - 0.5) < 1e-9
