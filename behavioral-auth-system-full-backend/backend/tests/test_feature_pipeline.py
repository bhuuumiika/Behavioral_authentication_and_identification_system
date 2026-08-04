from __future__ import annotations

import datetime as dt

from app.db.models.enums import FeatureVectorSource, Modality
from app.features.pipeline import FeatureExtractionPipeline
from app.schemas.events import KeyEventType, KeystrokeEvent, MouseEvent, MouseEventType

USER_ID = 42
SESSION_ID = "sess-1"


def _keystroke(t: dt.datetime) -> KeystrokeEvent:
    return KeystrokeEvent(
        user_id=USER_ID, session_id=SESSION_ID, timestamp=t,
        event_type=KeyEventType.KEY_DOWN, key_category="letter",
    )


def _mouse_move(t: dt.datetime, x: float, y: float) -> MouseEvent:
    return MouseEvent(
        user_id=USER_ID, session_id=SESSION_ID, timestamp=t,
        event_type=MouseEventType.MOVE, x=x, y=y,
    )


def test_pipeline_produces_vectors_for_each_window_size():
    pipeline = FeatureExtractionPipeline(window_sizes_seconds=(15, 30, 60))
    window_end = dt.datetime(2026, 1, 1, 12, 0, 0)
    events = [_keystroke(window_end - dt.timedelta(seconds=s)) for s in (5, 10, 20, 40)]

    results = pipeline.run(user_id=USER_ID, events=events, window_end=window_end)

    keystroke_results = [r for r in results if r.modality == Modality.KEYSTROKE]
    produced_sizes = {r.window_size_seconds for r in keystroke_results}
    assert produced_sizes == {15, 30, 60}

    # The 60s window should see more events than the 15s window.
    by_size = {r.window_size_seconds: r for r in keystroke_results}
    assert by_size[60].features["keydown_count"] >= by_size[15].features["keydown_count"]


def test_pipeline_handles_multiple_modalities_independently():
    pipeline = FeatureExtractionPipeline(window_sizes_seconds=(30,))
    window_end = dt.datetime(2026, 1, 1, 12, 0, 0)
    events = [
        _keystroke(window_end - dt.timedelta(seconds=5)),
        _mouse_move(window_end - dt.timedelta(seconds=10), 0, 0),
        _mouse_move(window_end - dt.timedelta(seconds=5), 50, 50),
    ]
    results = pipeline.run(user_id=USER_ID, events=events, window_end=window_end)
    modalities_seen = {r.modality for r in results}
    assert modalities_seen == {Modality.KEYSTROKE, Modality.MOUSE}


def test_pipeline_skips_windows_with_no_events():
    pipeline = FeatureExtractionPipeline(window_sizes_seconds=(15, 300))
    window_end = dt.datetime(2026, 1, 1, 12, 0, 0)
    # Event is 200s before window_end -> falls inside the 300s window but not the 15s window.
    events = [_keystroke(window_end - dt.timedelta(seconds=200))]
    results = pipeline.run(user_id=USER_ID, events=events, window_end=window_end)

    sizes_produced = {r.window_size_seconds for r in results}
    assert 15 not in sizes_produced
    assert 300 in sizes_produced


def test_pipeline_tags_source_correctly():
    pipeline = FeatureExtractionPipeline(window_sizes_seconds=(30,))
    window_end = dt.datetime(2026, 1, 1, 12, 0, 0)
    events = [_keystroke(window_end - dt.timedelta(seconds=5))]
    results = pipeline.run(
        user_id=USER_ID, events=events, window_end=window_end, source=FeatureVectorSource.ENROLLMENT
    )
    assert all(r.source == FeatureVectorSource.ENROLLMENT for r in results)


def test_feature_names_for_returns_stable_schema():
    names = FeatureExtractionPipeline.feature_names_for(Modality.KEYSTROKE)
    assert "mean_hold_time" in names
    assert "typing_speed_cpm" in names
    assert len(names) == len(set(names))  # no duplicate feature names
