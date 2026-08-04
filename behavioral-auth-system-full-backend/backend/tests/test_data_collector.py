from __future__ import annotations

import datetime as dt

from app.db.models.enums import FeatureVectorSource, Modality
from app.features.pipeline import FeatureExtractionPipeline
from app.schemas.events import KeyEventType, KeystrokeEvent
from app.services.data_collector import DataCollector

USER_ID = 1
SESSION_ID = "sess-collector"


def _kdown(t: dt.datetime) -> KeystrokeEvent:
    return KeystrokeEvent(
        user_id=USER_ID, session_id=SESSION_ID, timestamp=t,
        event_type=KeyEventType.KEY_DOWN, key_category="letter",
    )


def test_ingest_and_extract_produces_vectors_across_configured_windows():
    collector = DataCollector(pipeline=FeatureExtractionPipeline(window_sizes_seconds=(15, 30)))
    now = dt.datetime(2026, 1, 1, 12, 0, 0)
    events = [_kdown(now - dt.timedelta(seconds=s)) for s in (2, 5, 10, 20)]

    extracted = collector.ingest_and_extract(USER_ID, SESSION_ID, events, window_end=now)
    sizes = {e.window_size_seconds for e in extracted if e.modality == Modality.KEYSTROKE}
    assert sizes == {15, 30}


def test_buffer_accumulates_across_multiple_calls():
    collector = DataCollector(pipeline=FeatureExtractionPipeline(window_sizes_seconds=(60,)))
    now = dt.datetime(2026, 1, 1, 12, 0, 0)

    collector.ingest_and_extract(USER_ID, SESSION_ID, [_kdown(now - dt.timedelta(seconds=50))], window_end=now)
    first_count = collector.buffered_count(USER_ID, SESSION_ID)

    collector.ingest_and_extract(USER_ID, SESSION_ID, [_kdown(now - dt.timedelta(seconds=10))], window_end=now)
    second_count = collector.buffered_count(USER_ID, SESSION_ID)

    assert second_count > first_count


def test_prune_discards_events_older_than_largest_window():
    collector = DataCollector(pipeline=FeatureExtractionPipeline(window_sizes_seconds=(15,)))
    now = dt.datetime(2026, 1, 1, 12, 0, 0)

    old_event = _kdown(now - dt.timedelta(seconds=100))
    recent_event = _kdown(now - dt.timedelta(seconds=5))

    collector.ingest_and_extract(USER_ID, SESSION_ID, [old_event, recent_event], window_end=now)

    # Only the recent event should survive pruning (old_event is far outside the 15s window).
    assert collector.buffered_count(USER_ID, SESSION_ID) == 1


def test_empty_events_with_empty_buffer_returns_no_vectors():
    collector = DataCollector()
    result = collector.ingest_and_extract(USER_ID, "empty-session", [], window_end=dt.datetime.now(dt.timezone.utc))
    assert result == []


def test_clear_session_removes_buffer():
    collector = DataCollector(pipeline=FeatureExtractionPipeline(window_sizes_seconds=(60,)))
    now = dt.datetime(2026, 1, 1, 12, 0, 0)
    collector.ingest_and_extract(USER_ID, SESSION_ID, [_kdown(now)], window_end=now)
    assert collector.buffered_count(USER_ID, SESSION_ID) > 0

    collector.clear_session(USER_ID, SESSION_ID)
    assert collector.buffered_count(USER_ID, SESSION_ID) == 0


def test_source_tag_propagates_to_extracted_vectors():
    collector = DataCollector(pipeline=FeatureExtractionPipeline(window_sizes_seconds=(30,)))
    now = dt.datetime(2026, 1, 1, 12, 0, 0)
    extracted = collector.ingest_and_extract(
        USER_ID, SESSION_ID, [_kdown(now - dt.timedelta(seconds=5))],
        window_end=now, source=FeatureVectorSource.ENROLLMENT,
    )
    assert all(e.source == FeatureVectorSource.ENROLLMENT for e in extracted)
