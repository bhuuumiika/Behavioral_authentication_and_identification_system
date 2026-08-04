from __future__ import annotations

import datetime as dt

from app.features.base import FeatureWindow
from app.features.keystroke import KeystrokeFeatureExtractor
from app.schemas.events import KeyEventType, KeystrokeEvent

USER_ID = 1
SESSION_ID = "sess-1"


def _kdown(t: dt.datetime, is_error: bool = False) -> KeystrokeEvent:
    return KeystrokeEvent(
        user_id=USER_ID,
        session_id=SESSION_ID,
        timestamp=t,
        event_type=KeyEventType.KEY_DOWN,
        key_category="letter",
        is_error_correction=is_error,
    )


def _kup(t: dt.datetime) -> KeystrokeEvent:
    return KeystrokeEvent(
        user_id=USER_ID,
        session_id=SESSION_ID,
        timestamp=t,
        event_type=KeyEventType.KEY_UP,
        key_category="letter",
    )


def _window(start: dt.datetime, seconds: int) -> FeatureWindow:
    return FeatureWindow(start=start, end=start + dt.timedelta(seconds=seconds), size_seconds=seconds)


def test_empty_input_returns_zeroed_schema():
    extractor = KeystrokeFeatureExtractor()
    window = _window(dt.datetime(2026, 1, 1), 30)
    features = extractor.extract([], window)

    assert set(features.keys()) == set(extractor.FEATURE_NAMES)
    assert all(v == 0.0 for v in features.values())


def test_typing_speed_and_hold_time_computed_correctly():
    extractor = KeystrokeFeatureExtractor()
    base = dt.datetime(2026, 1, 1, 12, 0, 0)
    events = []
    # 10 key presses, each held 0.1s, spaced 0.2s apart (down-to-down)
    for i in range(10):
        down = base + dt.timedelta(seconds=i * 0.2)
        up = down + dt.timedelta(seconds=0.1)
        events.extend([_kdown(down), _kup(up)])

    window = _window(base, 30)
    features = extractor.extract(events, window)

    assert features["keydown_count"] == 10.0
    assert abs(features["mean_hold_time"] - 0.1) < 1e-9
    # 10 keys in 30s window -> (10/30)*60 = 20 cpm
    assert abs(features["typing_speed_cpm"] - 20.0) < 1e-9


def test_error_rate_reflects_backspace_corrections():
    extractor = KeystrokeFeatureExtractor()
    base = dt.datetime(2026, 1, 1, 12, 0, 0)
    events = []
    for i in range(4):
        down = base + dt.timedelta(seconds=i * 0.2)
        up = down + dt.timedelta(seconds=0.1)
        is_error = i == 0  # 1 of 4 keydowns is a correction
        events.extend([_kdown(down, is_error=is_error), _kup(up)])

    window = _window(base, 10)
    features = extractor.extract(events, window)
    assert abs(features["error_rate"] - 0.25) < 1e-9


def test_pause_detection_separates_long_gaps_from_flight_time():
    extractor = KeystrokeFeatureExtractor()
    base = dt.datetime(2026, 1, 1, 12, 0, 0)
    # Two quick keys, then a 2-second pause, then two more quick keys.
    events = [
        _kdown(base),
        _kup(base + dt.timedelta(seconds=0.1)),
        _kdown(base + dt.timedelta(seconds=0.2)),
        _kup(base + dt.timedelta(seconds=0.3)),
        _kdown(base + dt.timedelta(seconds=2.5)),
        _kup(base + dt.timedelta(seconds=2.6)),
    ]
    window = _window(base, 10)
    features = extractor.extract(events, window)
    assert features["pause_count"] == 1.0


def test_burst_ratio_high_for_rapid_typing():
    extractor = KeystrokeFeatureExtractor()
    base = dt.datetime(2026, 1, 1, 12, 0, 0)
    events = []
    for i in range(6):
        down = base + dt.timedelta(seconds=i * 0.05)  # very fast, below burst threshold
        up = down + dt.timedelta(seconds=0.02)
        events.extend([_kdown(down), _kup(up)])

    window = _window(base, 10)
    features = extractor.extract(events, window)
    assert features["burst_ratio"] == 1.0
