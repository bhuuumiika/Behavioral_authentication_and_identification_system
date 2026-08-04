from __future__ import annotations

import datetime as dt

from app.features.application_usage import ApplicationUsageFeatureExtractor
from app.features.base import FeatureWindow
from app.features.session_context import SessionContextFeatureExtractor
from app.schemas.events import ApplicationUsageEvent, SessionContextEvent

USER_ID = 1
SESSION_ID = "sess-1"


def _window(start: dt.datetime, seconds: int) -> FeatureWindow:
    return FeatureWindow(start=start, end=start + dt.timedelta(seconds=seconds), size_seconds=seconds)


def _app_gain(t: dt.datetime, name: str) -> ApplicationUsageEvent:
    return ApplicationUsageEvent(
        user_id=USER_ID, session_id=SESSION_ID, timestamp=t,
        application_name=name, event_type="foreground_gain",
    )


class TestApplicationUsageExtractor:
    def test_empty_input_returns_zeroed_schema(self):
        extractor = ApplicationUsageFeatureExtractor()
        features = extractor.extract([], _window(dt.datetime(2026, 1, 1), 60))
        assert set(features.keys()) == set(extractor.FEATURE_NAMES)

    def test_single_app_no_switches(self):
        extractor = ApplicationUsageFeatureExtractor()
        base = dt.datetime(2026, 1, 1, 9, 0, 0)
        events = [_app_gain(base, "vscode.exe")]
        features = extractor.extract(events, _window(base, 60))
        assert features["app_switch_count"] == 0.0
        assert features["unique_app_count"] == 1.0
        assert features["dominant_app_ratio"] == 1.0

    def test_switching_between_two_apps_counted(self):
        extractor = ApplicationUsageFeatureExtractor()
        base = dt.datetime(2026, 1, 1, 9, 0, 0)
        events = [
            _app_gain(base, "vscode.exe"),
            _app_gain(base + dt.timedelta(seconds=20), "chrome.exe"),
            _app_gain(base + dt.timedelta(seconds=40), "vscode.exe"),
        ]
        features = extractor.extract(events, _window(base, 60))
        assert features["app_switch_count"] == 2.0
        assert features["unique_app_count"] == 2.0

    def test_time_per_app_split_correctly(self):
        extractor = ApplicationUsageFeatureExtractor()
        base = dt.datetime(2026, 1, 1, 9, 0, 0)
        events = [
            _app_gain(base, "vscode.exe"),
            _app_gain(base + dt.timedelta(seconds=40), "chrome.exe"),
        ]
        features = extractor.extract(events, _window(base, 60))
        # vscode: 40s, chrome: 20s (until window end)
        assert features["mean_time_per_app"] == 30.0


def _login(t: dt.datetime) -> SessionContextEvent:
    return SessionContextEvent(user_id=USER_ID, session_id=SESSION_ID, timestamp=t, event_type="login")


def _idle_start(t: dt.datetime) -> SessionContextEvent:
    return SessionContextEvent(user_id=USER_ID, session_id=SESSION_ID, timestamp=t, event_type="idle_start")


def _idle_end(t: dt.datetime) -> SessionContextEvent:
    return SessionContextEvent(user_id=USER_ID, session_id=SESSION_ID, timestamp=t, event_type="idle_end")


def _interruption(t: dt.datetime) -> SessionContextEvent:
    return SessionContextEvent(user_id=USER_ID, session_id=SESSION_ID, timestamp=t, event_type="interruption")


class TestSessionContextExtractor:
    def test_active_and_idle_duration_split(self):
        extractor = SessionContextFeatureExtractor()
        base = dt.datetime(2026, 1, 1, 9, 0, 0)
        events = [
            _idle_start(base + dt.timedelta(seconds=10)),
            _idle_end(base + dt.timedelta(seconds=30)),  # 20s idle within a 60s window
        ]
        features = extractor.extract(events, _window(base, 60))
        assert features["idle_duration_seconds"] == 20.0
        assert features["active_duration_seconds"] == 40.0

    def test_interruption_count(self):
        extractor = SessionContextFeatureExtractor()
        base = dt.datetime(2026, 1, 1, 9, 0, 0)
        events = [_interruption(base + dt.timedelta(seconds=i)) for i in range(3)]
        features = extractor.extract(events, _window(base, 60))
        assert features["interruption_count"] == 3.0

    def test_time_of_day_cyclical_encoding_bounded(self):
        extractor = SessionContextFeatureExtractor()
        base = dt.datetime(2026, 1, 1, 9, 0, 0)
        features = extractor.extract([], _window(base, 60))
        assert -1.0 <= features["time_of_day_sin"] <= 1.0
        assert -1.0 <= features["time_of_day_cos"] <= 1.0
