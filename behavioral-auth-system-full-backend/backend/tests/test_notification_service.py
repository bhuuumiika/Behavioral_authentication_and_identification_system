from __future__ import annotations

from app.services.notification_service import (
    LogObserver,
    NotificationEvent,
    NotificationObserver,
    NotificationService,
    WindowsToastObserver,
)


class RecordingObserver(NotificationObserver):
    def __init__(self):
        self.received: list[NotificationEvent] = []

    def notify(self, event: NotificationEvent) -> None:
        self.received.append(event)


def test_default_service_has_a_log_observer():
    service = NotificationService()
    assert any(isinstance(o, LogObserver) for o in service._observers)


def test_publish_reaches_all_subscribed_observers():
    service = NotificationService(observers=[])
    observer_a = RecordingObserver()
    observer_b = RecordingObserver()
    service.subscribe(observer_a)
    service.subscribe(observer_b)

    event = NotificationEvent(level="warning", title="T", message="M", user_id=1)
    service.publish(event)

    assert observer_a.received == [event]
    assert observer_b.received == [event]


def test_unsubscribe_stops_delivery():
    service = NotificationService(observers=[])
    observer = RecordingObserver()
    service.subscribe(observer)
    service.unsubscribe(observer)

    service.publish(NotificationEvent(level="info", title="T", message="M"))
    assert observer.received == []


def test_log_observer_does_not_raise_on_any_level():
    observer = LogObserver()
    for level in ("info", "warning", "step_up", "critical", "unknown_level"):
        observer.notify(NotificationEvent(level=level, title="T", message="M"))


def test_windows_toast_observer_delegates_to_windows_control():
    calls = []

    class FakeWindowsControl:
        def send_toast_notification(self, title, message):
            calls.append((title, message))

    observer = WindowsToastObserver(windows_control=FakeWindowsControl())
    observer.notify(NotificationEvent(level="critical", title="Locked", message="Reason"))

    assert calls == [("Locked", "Reason")]


def test_notification_event_metadata_defaults_to_empty_dict():
    event = NotificationEvent(level="info", title="T", message="M")
    assert event.metadata == {}
    assert event.user_id is None
