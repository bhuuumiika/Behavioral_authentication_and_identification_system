from __future__ import annotations

import datetime as dt

from app.features.base import FeatureWindow
from app.features.mouse import MouseFeatureExtractor
from app.schemas.events import MouseEvent, MouseEventType

USER_ID = 1
SESSION_ID = "sess-1"


def _move(t: dt.datetime, x: float, y: float) -> MouseEvent:
    return MouseEvent(
        user_id=USER_ID, session_id=SESSION_ID, timestamp=t,
        event_type=MouseEventType.MOVE, x=x, y=y,
    )


def _click(t: dt.datetime, button: str = "left", down: bool = True) -> MouseEvent:
    return MouseEvent(
        user_id=USER_ID, session_id=SESSION_ID, timestamp=t,
        event_type=MouseEventType.CLICK_DOWN if down else MouseEventType.CLICK_UP,
        x=0, y=0, button=button,
    )


def _scroll(t: dt.datetime, delta: float) -> MouseEvent:
    return MouseEvent(
        user_id=USER_ID, session_id=SESSION_ID, timestamp=t,
        event_type=MouseEventType.SCROLL, x=0, y=0, scroll_delta=delta,
    )


def _window(start: dt.datetime, seconds: int) -> FeatureWindow:
    return FeatureWindow(start=start, end=start + dt.timedelta(seconds=seconds), size_seconds=seconds)


def test_empty_input_returns_zeroed_schema():
    extractor = MouseFeatureExtractor()
    features = extractor.extract([], _window(dt.datetime(2026, 1, 1), 30))
    assert set(features.keys()) == set(extractor.FEATURE_NAMES)


def test_velocity_computed_from_straight_line_movement():
    extractor = MouseFeatureExtractor()
    base = dt.datetime(2026, 1, 1, 12, 0, 0)
    # Move 100px in 1 second straight along x-axis -> velocity 100 px/s
    events = [_move(base, 0, 0), _move(base + dt.timedelta(seconds=1), 100, 0)]
    features = extractor.extract(events, _window(base, 10))
    assert abs(features["mean_velocity"] - 100.0) < 1e-6
    assert abs(features["total_distance"] - 100.0) < 1e-6


def test_straight_line_has_low_curvature_and_entropy():
    extractor = MouseFeatureExtractor()
    base = dt.datetime(2026, 1, 1, 12, 0, 0)
    events = [
        _move(base + dt.timedelta(seconds=i), i * 10, 0) for i in range(5)
    ]
    features = extractor.extract(events, _window(base, 10))
    assert features["mean_curvature"] < 0.01
    assert features["movement_entropy"] < 0.01  # all movement in one angle bin


def test_click_interval_and_count():
    extractor = MouseFeatureExtractor()
    base = dt.datetime(2026, 1, 1, 12, 0, 0)
    events = [
        _click(base, down=True),
        _click(base + dt.timedelta(seconds=0.5), down=True),
        _click(base + dt.timedelta(seconds=1.5), down=True),
    ]
    features = extractor.extract(events, _window(base, 10))
    assert features["click_count"] == 3.0
    assert abs(features["mean_click_interval"] - 0.75) < 1e-9


def test_scroll_features():
    extractor = MouseFeatureExtractor()
    base = dt.datetime(2026, 1, 1, 12, 0, 0)
    events = [_scroll(base, 10.0), _scroll(base + dt.timedelta(seconds=1), -20.0)]
    features = extractor.extract(events, _window(base, 10))
    assert features["scroll_count"] == 2.0
    assert abs(features["mean_scroll_delta"] - 15.0) < 1e-9


def test_idle_time_ratio_detects_long_gap():
    extractor = MouseFeatureExtractor()
    base = dt.datetime(2026, 1, 1, 12, 0, 0)
    events = [
        _move(base, 0, 0),
        _move(base + dt.timedelta(seconds=5), 10, 0),  # 5s idle gap > threshold
    ]
    features = extractor.extract(events, _window(base, 10))
    assert features["idle_time_ratio"] > 0.0
