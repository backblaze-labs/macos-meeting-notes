"""Persistent Calendar failure alerts and recovery behavior."""

from datetime import datetime

import httplib2
import pytest

from meeting_memory.service.calendar_watcher import CalendarWatcher
from meeting_memory.types.events import NotifyEvent


@pytest.mark.parametrize(
    ("error", "hint"),
    [
        (httplib2.ServerNotFoundError("private-host"), "DNS"),
        (OSError("private-network"), "connection"),
        (RuntimeError("secret-token"), "Calendar configuration"),
    ],
)
def test_calendar_watcher_waits_for_persistent_failure(error, hint, caplog) -> None:
    events: list[object] = []
    client = RecoveringCalendarClient(error)
    watcher = CalendarWatcher(client, events.append, 5, 90)

    for _ in range(2):
        watcher.poll_once()
    assert events == []
    watcher.poll_once()
    for _ in range(5):
        watcher.poll_once()

    assert len(events) == 1
    assert isinstance(events[0], NotifyEvent)
    assert hint in events[0].body
    assert "retry" in events[0].body.lower()
    assert str(error) not in events[0].body
    assert str(error) not in caplog.text


def test_calendar_watcher_recovers_silently_and_resets_failure_streak() -> None:
    events: list[object] = []
    client = RecoveringCalendarClient()
    watcher = CalendarWatcher(client, events.append, 5, 90)
    for _ in range(4):
        watcher.poll_once()
        watcher.poll_once()
        client.available = True
        watcher.poll_once()
        client.available = False
    assert events == []


def test_calendar_watcher_limits_notifications_across_recoveries() -> None:
    events: list[object] = []
    client = RecoveringCalendarClient()
    elapsed = 0.0
    watcher = CalendarWatcher(client, events.append, 5, 90, monotonic=lambda: elapsed)
    for _ in range(3):
        watcher.poll_once()
    assert len(events) == 1

    client.available = True
    watcher.poll_once()
    client.available = False
    elapsed = 1799.0
    for _ in range(3):
        watcher.poll_once()
    assert len(events) == 1
    elapsed = 1800.0
    watcher.poll_once()
    assert len(events) == 2
    elapsed = 3600.0
    watcher.poll_once()
    assert len(events) == 2


def test_calendar_pause_during_failure_does_not_notify() -> None:
    events: list[object] = []
    enabled = True

    class PausingClient:
        def list_upcoming_meetings(self, **_kwargs):
            nonlocal enabled
            enabled = False
            raise OSError("offline")

    watcher = CalendarWatcher(PausingClient(), events.append, 5, 90, enabled=lambda: enabled)
    for _ in range(3):
        enabled = True
        watcher.poll_once()
    assert events == []



class RecoveringCalendarClient:
    def __init__(self, error: Exception | None = None) -> None:
        self.available = False
        self.error = error or RuntimeError("calendar unavailable")

    def list_upcoming_meetings(
        self,
        *,
        now: datetime,
        lookahead_minutes: int,
        lookbehind_minutes: int = 0,
    ):
        del now, lookahead_minutes, lookbehind_minutes
        if not self.available:
            raise self.error
        return []

