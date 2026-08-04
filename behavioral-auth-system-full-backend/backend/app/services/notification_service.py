"""
Notification Service.

Implements the Observer pattern called out in the SOFTWARE ENGINEERING
REQUIREMENTS: `NotificationService` is the Subject; anything implementing
`NotificationObserver` can subscribe to be told about policy-relevant
events (WARN/STEP_UP/LOCK) without `AuthenticationEngine` knowing or caring
how many observers exist or what they do with the event.

Ships with two observers:
- `LogObserver`: always active, writes to the standard logger — the
  fallback that guarantees an event is never silently dropped even if no
  UI/OS-level observer is registered.
- `WindowsToastObserver`: wraps `WindowsControlModule.send_toast_notification`.

A future `WebSocketObserver` (streaming to the Live Monitoring dashboard)
plugs in the same way — subscribe an instance, no changes to this module or
to `AuthenticationEngine`.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class NotificationEvent:
    level: str  # "info" | "warning" | "step_up" | "critical"
    title: str
    message: str
    user_id: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class NotificationObserver(ABC):
    @abstractmethod
    def notify(self, event: NotificationEvent) -> None:
        raise NotImplementedError


class LogObserver(NotificationObserver):
    """Always-on fallback observer — every event is at minimum logged."""

    _LEVEL_TO_LOG_FN = {
        "info": logger.info,
        "warning": logger.warning,
        "step_up": logger.warning,
        "critical": logger.critical,
    }

    def notify(self, event: NotificationEvent) -> None:
        log_fn = self._LEVEL_TO_LOG_FN.get(event.level, logger.info)
        log_fn("[%s] %s: %s (user_id=%s)", event.level.upper(), event.title, event.message, event.user_id)


class WindowsToastObserver(NotificationObserver):
    """Surfaces the event as a native Windows toast notification."""

    def __init__(self, windows_control=None) -> None:
        from app.platform.windows_control import WindowsControlModule

        self.windows_control = windows_control or WindowsControlModule()

    def notify(self, event: NotificationEvent) -> None:
        self.windows_control.send_toast_notification(event.title, event.message)


class NotificationService:
    """Subject: holds a list of observers and broadcasts every published event to all of them."""

    def __init__(self, observers: list[NotificationObserver] | None = None) -> None:
        # LogObserver is always present so nothing is ever silently dropped,
        # even in a minimal deployment with no OS/UI observer registered.
        self._observers: list[NotificationObserver] = observers if observers is not None else [LogObserver()]

    def subscribe(self, observer: NotificationObserver) -> None:
        self._observers.append(observer)

    def unsubscribe(self, observer: NotificationObserver) -> None:
        self._observers.remove(observer)

    def publish(self, event: NotificationEvent) -> None:
        for observer in self._observers:
            observer.notify(event)
