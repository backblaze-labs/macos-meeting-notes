"""Tests for background calendar polling."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httplib2
import pytest

from meeting_memory.service.calendar_watcher import CalendarWatcher
from meeting_memory.types.events import MeetingDetected, NotifyEvent
from meeting_memory.types.meeting import CalendarMeeting


def test_calendar_watcher_emits_each_meeting_once() -> None:
    now = datetime(2026, 6, 11, 9, 0, tzinfo=UTC)
    events: list[object] = []
    watcher = CalendarWatcher(
        client=FakeCalendarClient(
            [
                CalendarMeeting(
                    "soon",
                    "Standup",
                    now + timedelta(minutes=4),
                    "meet",
                    now + timedelta(minutes=34),
                ),
                CalendarMeeting("later", "Planning", now + timedelta(minutes=10), "zoom"),
            ]
        ),
        event_sink=events.append,
        notify_minutes_before=5,
        poll_interval_seconds=120,
        now=lambda: now,
    )

    watcher.poll_once()
    watcher.poll_once()

    assert events == [
        MeetingDetected(
            "soon",
            "Standup",
            now + timedelta(minutes=4),
            "meet",
            now + timedelta(minutes=34),
        )
    ]


def test_calendar_watcher_with_zero_schedules_notification_at_meeting_start() -> None:
    now = datetime(2026, 6, 11, 9, 0, tzinfo=UTC)
    events: list[object] = []
    sleeps: list[float] = []
    meeting = CalendarMeeting(
        "starting-soon",
        "Interview",
        now + timedelta(seconds=90),
        "meet",
        now + timedelta(minutes=30),
    )
    watcher = CalendarWatcher(
        client=FakeCalendarClient(
            [meeting],
            expected_lookahead=2,
            expected_lookbehind=2,
        ),
        event_sink=events.append,
        notify_minutes_before=0,
        poll_interval_seconds=120,
        now=lambda: now,
        sleeper=sleeps.append,
        thread_factory=ImmediateThread,
    )

    watcher.poll_once()

    assert sleeps == [90]
    assert events == [
        MeetingDetected(
            "starting-soon",
            "Interview",
            now + timedelta(seconds=90),
            "meet",
            now + timedelta(minutes=30),
        )
    ]


def test_calendar_watcher_with_zero_catches_recently_started_meetings() -> None:
    now = datetime(2026, 6, 11, 9, 0, tzinfo=UTC)
    events: list[object] = []
    client = FakeCalendarClient(
        [
            CalendarMeeting(
                "just-started",
                "Design Review",
                now - timedelta(seconds=30),
                "zoom",
                now + timedelta(minutes=30),
            )
        ],
        expected_lookahead=2,
        expected_lookbehind=2,
    )
    watcher = CalendarWatcher(
        client=client,
        event_sink=events.append,
        notify_minutes_before=0,
        poll_interval_seconds=120,
        now=lambda: now,
    )

    watcher.poll_once()

    assert client.calls == [(2, 2)]
    assert events == [
        MeetingDetected(
            "just-started",
            "Design Review",
            now - timedelta(seconds=30),
            "zoom",
            now + timedelta(minutes=30),
        )
    ]


def test_calendar_watcher_reports_sanitized_poll_errors(caplog) -> None:
    events: list[object] = []
    watcher = CalendarWatcher(
        client=FailingCalendarClient(),
        event_sink=events.append,
        notify_minutes_before=5,
        poll_interval_seconds=120,
        now=lambda: datetime(2026, 6, 11, 9, 0, tzinfo=UTC),
    )

    for _ in range(3):
        watcher.poll_once()

    assert isinstance(events[0], NotifyEvent)
    assert events[0].title == "Calendar unavailable"
    assert "Check Calendar configuration" in events[0].body
    assert "calendar unavailable" not in events[0].body
    assert "calendar unavailable" not in caplog.text


def test_calendar_pause_after_provider_return_emits_no_meeting() -> None:
    enabled = True
    events: list[object] = []
    now = datetime(2026, 6, 11, 9, 0, tzinfo=UTC)

    class PausingClient:
        def list_upcoming_meetings(self, **_kwargs):
            nonlocal enabled
            enabled = False
            return [CalendarMeeting("event", "Private", now, "meet")]

    watcher = CalendarWatcher(
        client=PausingClient(),
        event_sink=events.append,
        notify_minutes_before=0,
        poll_interval_seconds=120,
        now=lambda: now,
        enabled=lambda: enabled,
    )

    watcher.poll_once()

    assert events == []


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


class FakeCalendarClient:
    def __init__(
        self,
        meetings: list[CalendarMeeting],
        *,
        expected_lookahead: int = 7,
        expected_lookbehind: int = 0,
    ):
        self.meetings = meetings
        self.expected_lookahead = expected_lookahead
        self.expected_lookbehind = expected_lookbehind
        self.calls: list[tuple[int, int]] = []

    def list_upcoming_meetings(
        self,
        *,
        now: datetime,
        lookahead_minutes: int,
        lookbehind_minutes: int = 0,
    ):
        del now
        self.calls.append((lookahead_minutes, lookbehind_minutes))
        assert lookahead_minutes == self.expected_lookahead
        assert lookbehind_minutes == self.expected_lookbehind
        return self.meetings


class FailingCalendarClient:
    def list_upcoming_meetings(
        self,
        *,
        now: datetime,
        lookahead_minutes: int,
        lookbehind_minutes: int = 0,
    ):
        del now, lookahead_minutes, lookbehind_minutes
        raise RuntimeError("calendar unavailable")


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


class ImmediateThread:
    def __init__(self, *, target, args=(), daemon=None):
        del daemon
        self.target = target
        self.args = args

    def start(self) -> None:
        self.target(*self.args)
