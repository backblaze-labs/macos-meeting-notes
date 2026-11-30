# Feature: Calendar Notifications

## Purpose

Detect upcoming Google Meet or Zoom events and prompt the user to start or stop
recording at the right time.

Calendar is an optional capability. Recording Core remains available without
Google credentials, OAuth, or network access; see
[`../local-first-contract.md`](../local-first-contract.md).

## Inputs

- `GOOGLE_CALENDAR_CREDENTIALS_FILE`
- `GOOGLE_CALENDAR_ID`
- `NOTIFY_MINUTES_BEFORE`
- `CALENDAR_POLL_INTERVAL`
- Google Calendar OAuth token stored in Keychain

## Outputs

- `MeetingDetected` events from the watcher
- Pre-meeting macOS notification with `Record`
- Meeting-end notification with `Stop` when a recording has an event end time
- Calendar-derived recording title

## Threading

Calendar polling runs in `CalendarWatcher` on a background thread. The watcher
emits typed events into the tray queue; `RumpsTrayApp` renders notifications on
the UI thread.

Google API connections prefer IPv4 before falling back to IPv6. This avoids
long watcher stalls on networks that advertise IPv6 DNS records but cannot
actually route IPv6 traffic. Polling continues at the configured interval after
failures. The first two consecutive failures are logged as warnings without a
notification; the third failure can notify. Each uninterrupted outage produces
at most one notification, and notifications are at least 30 minutes apart per
app session, including across successful polls. A successful poll silently
resets the failure streak, without resetting the notification cooldown.

Failure notifications distinguish DNS resolution and connection failures from
other Calendar failures using fixed recovery text. Provider exception messages
are never shown or logged. Logs include the exception type and failure count;
a successful poll after failures logs recovery. Recording remains available.

## Behavior Notes

- `GOOGLE_CALENDAR_ID=all` is the default and scans every non-deleted calendar
  accessible to the authenticated account.
- Set `GOOGLE_CALENDAR_ID=primary` or a specific calendar ID to narrow the
  watcher.
- Meeting detection checks event description, location, and native
  `hangoutLink` fields for Meet or Zoom URLs.
- Events where the authenticated account's self attendee response is
  `declined` are ignored and do not produce recording notifications.
- Dismissing `Record` does not start recording.
- Notification visibility can still be affected by macOS notification
  permissions and Focus settings.
- In the accepted target, `unconfigured` Calendar state suppresses watching and
  reminders without blocking ad-hoc recording.

## Related Files

- `src/meeting_memory/repo/calendar_client.py`
- `src/meeting_memory/service/calendar_watcher.py`
- `src/meeting_memory/service/recording_context.py`
- `src/meeting_memory/types/events.py`
- `src/meeting_memory/ui/tray.py`
- `src/meeting_memory/ui/controller.py`
- `src/meeting_memory/ui/notifications.py`

## Tests

- `tests/test_calendar_client.py`
- `tests/test_calendar_watcher.py`
- `tests/test_recording_context.py`
- `tests/test_tray_notifications.py`
- `tests/test_tray_recording_context.py`
