# Software Requirements Specification
# `macos-meeting-notes`: Meeting Memory macOS Meeting Notes App

**Status:** Draft  
**Author:** Meeting Memory contributors
**Date:** 2026-08-17
**Version:** 0.11
**Methodology:** RFC-inspired SRS (requirement language per RFC 2119: MUST / SHOULD / MAY / MUST NOT)

**Revision note (v0.2):** Added a second, first-class design goal: **the
repository must be easy for AI coding agents to read and modify**. It uses an
`AGENTS.md` control surface, import-enforced module layering, mechanical
structural tests, a doctor preflight, and fail-fast config. §7 was restructured
into enforced layers (§7.1, §7.5, §7.6) and all v0.1 Open Questions were
resolved (§11).

**Revision note (v0.3):** Aligned the spec with the implemented macOS app wrapper, LaunchAgent workflow, all-calendar default (`GOOGLE_CALENDAR_ID=all`), notification actions (`Record`, `Open`, `Stop`), status-bar recording timer, calendar-context recording titles, configurable summary prompt, recording auto-stop, temp-recording recovery, retry/backoff, failed-processing retry, local search, separate `transcript.md` / `notes.md` artifacts, Calendar-derived speaker candidates, and manual speaker aliases. Remaining product limitations are called out in §10.

**Revision note (v0.4):** Accepted the phased local-first capability contract.
Recording Core is the only first-value gate; Transcription, Backup, Calendar,
and Notes are independent optional capabilities. The current fail-fast runtime
is explicitly legacy until the implementation phases replace it. See §2.5 and
`docs/local-first-contract.md`. The v0.6 onboarding policy supersedes the
Backup-optional portion of this historical note.

**Revision note (v0.5):** Made the durable WAV-to-M4A boundary independent of
the host's optional AudioToolbox AAC encoder. Conversion prefers AVFoundation
and falls back offline to a separately bundled, minimal LGPL FFmpeg executable
compiled from pinned source with networking and unrelated codecs disabled.

**Revision note (v0.6):** Made a complete Backblaze B2 configuration a required
onboarding gate. Recording remains locally durable and provider failures remain
isolated after setup; Transcription, Calendar, and Notes remain optional.

**Revision note (v0.7):** Split the editable Notes file into provider
instructions and a local-only Markdown layout. The typed Anthropic JSON
contract remains fixed, while users can rename and reorder the visible report
sections with validated placeholders.

**Revision note (v0.8):** Replaced the combined raw Notes editor with a native
customization workspace. AI Instructions and Report Layout are separate tabs;
the layout tab provides editable titles, section ordering, metadata controls,
a live preview, and optional advanced Markdown. The app-owned storage marker
remains an internal compatibility detail and is never shown in the standard
editor.

**Revision note (v0.9):** Replaced the fixed three-output customization model
with versioned Notes profiles. Templates provides Classic and Personal Focus
recipes; Advanced controls the exact generated sections, audience, format, and
guidance. Required template fields are validated before saving.

**Revision note (v0.10):** Made Local transcription the enabled default on
supported Apple Silicon systems, with explicit model preparation, pinned
Whisper/Nemotron inference, automatic language detection, and durable attempt
identity. AssemblyAI now requires explicit provider selection and versioned
external-audio consent. Legacy keys do not infer consent, and preparation does
not process historical recordings. B2 onboarding and existing Anthropic data
boundaries remain in effect.

**Revision note (v0.11):** B2 Backup is optional again. Local recording and
default doctor readiness require only Recording Core. Enabling Backup requires
an authorization warning for sending meeting audio and transcripts to B2.
This supersedes the required-backup onboarding policy introduced in v0.6.

---

## Table of Contents

1. [Introduction](#1-introduction)
2. [Overall Description](#2-overall-description)
3. [External Interface Requirements](#3-external-interface-requirements)
4. [Functional Requirements](#4-functional-requirements)
5. [Non-Functional Requirements](#5-non-functional-requirements)
6. [Data Models](#6-data-models)
7. [System Architecture](#7-system-architecture)
8. [Configuration Reference](#8-configuration-reference)
9. [Constraints and Assumptions](#9-constraints-and-assumptions)
10. [Future Work (Out of Scope for v1)](#10-future-work-out-of-scope-for-v1)
11. [Resolved Decisions](#11-resolved-decisions)

---

## 1. Introduction

### 1.1 Purpose

This document specifies the requirements for **Meeting Memory**, a macOS menu
bar application whose repository is named **macos-meeting-notes**. The app
records meetings locally, backs up portable artifacts to optional Backblaze B2
storage, and can optionally transcribe them with speaker diarization and
generate AI summaries.

### 1.2 Scope

`macos-meeting-notes` is a Python application repository targeting macOS. It is designed as a personal productivity tool and as a Backblaze B2 sample demonstrating local-first AI data pipelines with object storage as the durable backup layer.

Naming is intentionally split during the low-risk external rename: the visible app remains **Meeting Memory**, the Python import package remains `meeting_memory`, and the CLI remains `meeting-memory`. The macOS bundle ID, Keychain service, LaunchAgent label, and log paths keep their current `meeting-memory` identifiers until a deliberate migration is planned.

It is a native, local-first B2 sample: rather than a browser upload flow, it
captures real system + microphone audio on the desktop and saves it locally.
B2 is the optional durable archive; users may opt into calendar context,
external transcription, and derived notes. Speech recognition and diarization
use Local by default on supported Apple Silicon systems.

A **second, explicit design goal** sits alongside the user-facing app: the
repository itself must be **easy for AI coding agents to read and modify**.
The repo uses an authoritative `AGENTS.md`, import-enforced layering,
mechanical structural tests, a doctor preflight, and fail-fast configuration
(see §7.5 and §7.6).

### 1.3 Definitions

| Term | Definition |
|---|---|
| **Meeting** | A calendar event with a Google Meet or Zoom URL |
| **Recording session** | The period between "Start Recording" and "Stop Recording" |
| **Audio mode** | A tray-selectable native capture policy for the next recording; it does not change macOS audio devices |
| **Native audio helper** | The bundled Swift subprocess that captures ScreenCaptureKit/Core Audio streams and writes WAV data |
| **Diarization** | Speaker segmentation: labeling transcript segments by speaker identity |
| **Meeting slug** | URL-safe identifier derived from the meeting date/time and calendar title (e.g. `2026-06-10_09-00_standup`) |
| **Meeting directory** | Local folder `$MEETINGS_DIR/<slug>/` containing `recording.m4a`, `transcript.md`, and optional `notes.md` |
| **B2** | Backblaze B2 cloud storage, accessed via the S3-compatible API |

### 1.4 References

- MLX Whisper and Nemotron model cards and pinned manifests
- AssemblyAI transcription API and data-control documentation
- Anthropic Claude API (claude-sonnet-5)
- Google Calendar API v3
- Apple ScreenCaptureKit and Core Audio frameworks
- RFC 2119 key words for requirement levels
- Backblaze B2 S3-compatible API

---

## 2. Overall Description

### 2.1 Product Perspective

**Meeting Memory** is a standalone macOS application with no server-side
component, maintained in the `macos-meeting-notes` repository. It runs as a
menu bar process, interfaces with external services (Google Calendar,
AssemblyAI when explicitly selected, Anthropic, B2) via HTTPS, and reads/writes
to the local filesystem. Recognition and diarization default to a local MLX
subprocess on native Apple Silicon macOS with Metal.
There is no web UI, no application database, and no always-on server.

```
┌─────────────────────────────────────────────────┐
│                  macOS                           │
│  ┌──────────────┐    ┌───────────────────────┐  │
│  │  meeting-    │    │  ~/Meetings/           │  │
│  │  memory      │◄──►│    2026-06-10_standup/ │  │
│  │  (tray app)  │    │      transcript.md     │  │
│  └──────┬───────┘    │      recording.m4a     │  │
│         │            └───────────────────────┘  │
│  ┌──────▼────────────┐                          │
│  │ Native Audio      │                          │
│  │ system + mic      │                          │
│  │ or muted system   │                          │
│  └───────────────────┘                          │
└────────────────────────┬────────────────────────┘
                         │
           ┌─────────────┴─────────────────────┐
           ▼                                   ▼
  Local MLX subprocess                  External capabilities
  Whisper + Nemotron                    B2 Backup (optional)
  (Apple Silicon + Metal)               Calendar / Anthropic (optional)
                                        AssemblyAI (explicit consent)

  Explicit preparation downloads pinned model weights from Hugging Face.
  Local inference sends no meeting content to a transcription provider.
```

### 2.2 Product Functions (Summary)

- F0: Local-first capability readiness: allow recording without B2 configuration while preserving local artifacts through provider failures
- F1: Optional calendar watching: detect upcoming meetings with video conferencing links
- F2: Pre-meeting notification: remind the user to start recording
- F3: Audio recording: natively capture system audio with optional microphone and playback by mode
- F4: Optional transcription: diarized speech-to-text via Local by default;
  AssemblyAI only after explicit selection and consent
- F5: Optional summarization: extract summary, decisions, and action items via Claude
- F6: Local storage: save structured markdown + audio to `~/Meetings/`
- F7: Required B2 backup: upload meeting artifacts to Backblaze B2 after local write
- F8: Tray menu: control recording, browse recent meetings, trigger sync
- F9: Completion notification: alert user when transcript is ready
- F10: Local macOS app wrapper: install, reload, launch, quit, and optionally start at login
- F11: Local search and retry tools: search stored meetings and retry failed processing

### 2.3 User Characteristics

Primary user: a knowledge worker who attends multiple video meetings per week, wants a private transcript archive, and uses Claude Code or other AI tools to query their meeting history.

Technical profile: no Terminal or developer experience is required for the
first-value path. Advanced development and legacy-checkout workflows may use
the CLI.

### 2.4 Constraints

- macOS 15 (Sequoia) or later
- The current source-checkout wrapper requires Python 3.11+ and Xcode Command
  Line Tools; the Phase 6 distributed target MUST bundle its runtime/helper and
  MUST NOT require developer tools
- Recording requires the user to explicitly trigger start/stop (no fully automatic recording)
- Recording Core preserves captures without internet access after onboarding
- B2 credentials are required only when enabling Backup; uploads require internet access,
  while a temporary provider or network failure does not remove local artifacts
- Local transcription requires native arm64 Apple Silicon macOS, Metal,
  runtime dependencies, and explicitly prepared weights; inference then works
  offline. External transcription, Anthropic, Calendar, and B2 need internet
  access for their own enabled network operations
- Google Calendar OAuth credentials are required only for the optional Calendar capability
- The current checkout-installed `.app` is a local wrapper around this repo and
  Python environment; the Phase 6 distributed target is signed, notarized, and
  standalone

### 2.5 Local-First Capability Contract

`docs/local-first-contract.md` is canonical for composition, readiness,
durable-audio lifecycle, privacy/data egress, secret ownership, compatible
migration, and phase acceptance. If a pre-v0.4 statement implies that an
provider reachability blocks local commit, the local-first contract takes
precedence.

**REQ-LF-01** A new user MUST be able to use the normal recording UI without
configuring Backup. B2 Backup MUST be optional and unconfigured on a fresh profile.
Before enabling it, the app MUST warn the user to confirm authorization to send
meeting audio and transcripts to the destination bucket under applicable policies. After setup, a temporary network or provider failure MUST
NOT prevent local commit, playback, or reveal-in-Finder behavior.

**REQ-LF-02** The application MUST model Recording Core, Transcription, Backup,
Calendar, and Notes as separate capabilities. Only Recording Core MAY gate access to Start Recording. Live B2 reachability
MUST NOT gate local commit after onboarding.

**REQ-LF-03** Each capability MUST report exactly one of `unconfigured`,
`checking`, `ready`, `degraded`, or `failed`, with a plain-language summary and
an actionable recovery step. `unconfigured`, `degraded`, and `failed` MUST have
a non-empty action; only `checking` and `ready` MAY omit it.

**REQ-LF-04** The default doctor and in-app setup check MUST share one typed
readiness report. Default doctor success MUST require only usable Recording Core; Transcription, Calendar, and Notes failures MUST remain
visible and non-blocking.

**REQ-LF-05** The application MUST commit durable local audio plus its schema-v2
metadata stub before invoking an optional remote adapter. Optional failures
MUST NOT delete, replace, or hide that local artifact.

**REQ-LF-06** Before an integration is enabled, the app MUST identify what data
leaves the Mac, which provider receives it, and what automatic trigger sends it.

**REQ-LF-07** Runtime API secrets and OAuth tokens MUST be owned by the installed
app and stored in macOS Keychain in the target progressive-configuration flow.
They MUST NOT appear in diagnostics, logs, notifications, or meeting artifacts.

**REQ-LF-08** Migration from recognized `.env` values MUST be explicit,
non-destructive, and compatible with existing meeting data and identifiers. The
app MUST NOT delete or rewrite `.env` automatically.

**REQ-LF-09** Delivery MUST follow the acceptance phases in the canonical
contract. Contract/type work MUST NOT claim that later runtime, onboarding, or
standalone-distribution acceptance criteria are already implemented.

**REQ-LF-10** Enabling an integration MUST apply its documented automatic
trigger only to recordings committed after opt-in. Historical meeting
processing or upload MUST require an explicit user backfill/retry action.

---

## 3. External Interface Requirements

### 3.1 Google Calendar API

**REQ-EXT-01** When Calendar is configured, the application MUST authenticate to the Google Calendar API using OAuth 2.0 with the `https://www.googleapis.com/auth/calendar.readonly` scope.

**REQ-EXT-02** OAuth tokens MUST be stored in the macOS Keychain, not in a plain-text file on disk.

**REQ-EXT-03** The application MUST support a one-time interactive auth flow triggered by `python -m meeting_memory auth`, which opens a browser and saves the resulting token to the macOS Keychain.

**REQ-EXT-04** The application MUST automatically refresh expired OAuth tokens using the stored refresh token, without user interaction.

### 3.2 AssemblyAI Transcription API

**REQ-EXT-05** Only when AssemblyAI is explicitly selected, enabled, and covered
by accepted `external-audio-v1` consent, the application MUST upload audio using
the `assemblyai` Python SDK (not raw HTTP). A key, legacy import, or Local
failure MUST NOT select or authorize AssemblyAI.

**REQ-EXT-06** Every AssemblyAI transcription request MUST include
`speaker_labels=True` to enable diarization.

**REQ-EXT-07** An explicitly selected and consented AssemblyAI job MUST support
persisted-ID polling with a 5-second interval and maximum wait of 30 minutes.
Local MUST NOT poll an inherited remote ID.

**REQ-EXT-08** If the transcription job fails (status `error`), the application MUST update the existing `transcript.md` stub with a safe failure state and recovery action, MUST NOT expose a raw provider exception, and MUST preserve the committed local audio.

### 3.3 Anthropic Claude API

**REQ-EXT-09** When Notes is configured and invoked, the application MUST use the `anthropic` Python SDK to call Claude, defaulting to `claude-sonnet-5` and honoring an optional `ANTHROPIC_MODEL` override (§8). The app does not override Sonnet's adaptive-thinking effort level.

**REQ-EXT-10** The summarization prompt MUST request one strict structured
response in a single call. The built-in Classic profile requests Summary,
Decisions, and Action Items. A saved Notes profile instead requests exactly
its configured section IDs in the configured order.

**REQ-EXT-11** If the Claude API call fails or times out, the application MUST leave `transcript.md` untouched and write a failed/skipped derived-notes state without blocking transcript completion.

**REQ-EXT-12** Each Anthropic Notes-generation request MUST contain the fixed output-schema
instructions, the configured editable instruction block, and only
speaker-confirmed transcript text. A fixed, non-editable identity contract MUST
require the reviewed labels and forbid reidentifying anonymous speakers from
mentions, topics, or Calendar context. Explicitly stated task recipients MAY
still be named without identifying the speaker. The request MUST NOT include
a Calendar attendee prefix, the local Markdown layout, or more than the first
60,000 transcript characters. Speaker-identification requests instead follow the fixed Haiku input/output contract in REQ-F4-04.

### 3.4 Backblaze B2 (S3-Compatible API)

**REQ-EXT-13** When Backup is configured and invoked, the application MUST access B2 exclusively via the S3-compatible API endpoint (`B2_ENDPOINT`). The b2-native API MUST NOT be used.

**REQ-EXT-14** Every `boto3` S3 client instance MUST be initialized with `botocore.config.Config(user_agent_extra='b2ai-meeting-memory')`.

**REQ-EXT-15** When B2 configuration is supplied through the legacy `.env` or
process-environment compatibility paths, it MUST use the following names; no
alternate environment aliases are accepted. The app-managed target stores the
secret values in Keychain per REQ-LF-07:
```
B2_APPLICATION_KEY_ID
B2_APPLICATION_KEY
B2_ENDPOINT
B2_REGION
B2_BUCKET_NAME
```

### 3.5 Audio Capture Interface

**REQ-EXT-16** In Full Meeting mode, the application MUST capture system audio and the current macOS default microphone while leaving system playback audible through the current output device.

**REQ-EXT-17** In Silent System Only mode, the application MUST capture system audio, MUST NOT capture the microphone, and MUST mute playback for the recording's lifetime.

**REQ-EXT-17a** Neither audio mode MAY change the current macOS input or output device. BlackHole, Aggregate Devices, Multi-Output Devices, and per-device environment configuration MUST NOT be required.

**REQ-EXT-17b** During Full Meeting capture, the app MUST observe changes to the
macOS default input and output devices without changing either selection. It
MUST retain bounded route-change diagnostics, surface a visible warning, and
refresh the active native capture configuration after a route change.

**REQ-EXT-18** If native capture cannot start because the helper, hardware, or macOS permissions are unavailable, the application MUST surface a visible, actionable error rather than silently failing.

**REQ-EXT-19** Audio MUST be captured at 16000 Hz sample rate, mono channel,
and encoded as a 16-bit PCM WAV during capture. Before local publication or
upload, it MUST be converted to a validated 16000 Hz mono AAC-bearing M4A.
Conversion MUST prefer AVFoundation when the host exposes AAC encoding and MUST
otherwise use the bundled, offline, minimal LGPL encoder. The fallback MUST
have networking disabled and MUST accept only the app's fixed WAV-to-AAC/M4A
operation.

---

## 4. Functional Requirements

### F1: Calendar Watcher

**REQ-F1-01** When Calendar is `ready` or `degraded`, the calendar watcher MUST start automatically when the application launches. When Calendar is `unconfigured` or `failed`, the watcher MUST remain stopped without blocking ad-hoc recording.

**REQ-F1-02** The watcher MUST poll the Google Calendar API every 120 seconds (configurable via `CALENDAR_POLL_INTERVAL`).

**REQ-F1-03** The watcher MUST fetch events that start within the next `NOTIFY_MINUTES_BEFORE + 2` minutes (lookahead window) from the calendar scope configured by `GOOGLE_CALENDAR_ID`. The default value `all` means every non-deleted calendar accessible to the authenticated account; `primary` or a specific calendar ID narrows the scope.

**REQ-F1-04** An event is considered a "meeting" if its `description`,
`location`, Google Calendar `hangoutLink`, or Google Calendar `conferenceData`
fields contain at least one of:
- `meet.google.com`
- `zoom.us/j/`
- `zoom.us/s/`

**REQ-F1-05** Events whose self attendee response is `declined` MUST NOT be considered meetings for notification purposes.

**REQ-F1-06** The watcher MUST NOT fire a notification for the same event more than once per application session.

**REQ-F1-07** The watcher MUST run on a background thread and MUST NOT block the tray menu or any UI interaction.

**REQ-F1-08** Calendar polling MUST continue after a failed poll and MUST NOT
notify before three consecutive failures. Each uninterrupted outage MUST
produce at most one notification, with at least 30 minutes between notifications
per app session, including across recoveries. A successful poll MUST silently
reset the failure streak while retaining the notification cooldown. DNS and
connection failures MUST offer fixed network recovery hints; other failures
MUST offer a Calendar configuration/authorization hint. Logs and notifications
MUST NOT expose provider exception messages. Disabling Calendar MUST suppress
failure notifications.

### F2: Pre-Meeting Notification

**REQ-F2-01** When a meeting is detected (per REQ-F1-04) that starts within `NOTIFY_MINUTES_BEFORE` minutes, the application MUST send a macOS User Notification with:
- Title: `"Meeting starting soon"`
- Body: `"<calendar_title> starts in <N> minutes"`
- Action button: `"Record"`: clicking starts recording immediately and
  dismisses the meeting-start notification

**REQ-F2-02** The application MUST send the notification no more than once per detected meeting, regardless of how many polling cycles occur before the meeting starts.

**REQ-F2-03** If the user dismisses the notification without clicking "Record", no recording MUST be started automatically.

### F3: Recording Control

**REQ-F3-01** The app menu MUST expose a **Start Recording** item when no recording is active, and a **Stop Recording** item (with recording duration) when a session is active. The sidebar (F8) MUST mirror this with a record button and a stop button that carries the live duration. While recording, the status-bar title MUST show a recording dot and a live duration timer.

**REQ-F3-02** The application MUST NOT allow more than one recording session to be active at a time. If **Start Recording** is triggered while a session is active, it MUST be ignored.

**REQ-F3-03** The app MUST make recording state visible through the status-bar timer, the **Stop Recording** menu label, and the sidebar's stop button, which shows the live timer and, on an audio warning, the orange warning tint plus a `⚠︎` tooltip. The status-bar timer remains visible when the sidebar is hidden.

**REQ-F3-04** The application MUST accept start-recording input from three sources: (a) the app menu item, (b) the sidebar's record button, (c) the "Record" action in a pre-meeting notification. It MUST accept stop-recording input from the menu, the sidebar, and a "Stop" notification action.

**REQ-F3-05** When recording starts, the application MUST resolve a title from the matched calendar event within ±5 minutes when available. If no matching event is available, manual tray starts SHOULD prompt for an ad-hoc title before falling back to `"Untitled"`.

**REQ-F3-06** The recording MUST be written incrementally to an app-owned
staging directory on the same filesystem as `MEETINGS_DIR` to prevent data loss
and permit atomic publication if the application crashes. Legacy system-temp
recordings remain discoverable only for compatible recovery.

**REQ-F3-07** A configurable maximum recording duration (`MAX_RECORDING_MINUTES`, default: 180) MUST exist in settings and preferences. If this limit is reached, the application MUST automatically stop recording, atomically commit the local artifacts, emit the recording-committed event, and enqueue only jobs whose capabilities are configured for that new recording.

**REQ-F3-08** The tray MUST expose Full Meeting and Silent System Only as the two audio modes for the next recording. Mode changes while recording MUST be rejected.

**REQ-F3-09** The native capture helper MUST stop and finalize its staging WAV
when its owning application process exits. It MUST also enforce an independent
watchdog slightly beyond `MAX_RECORDING_MINUTES`, so a crashed or unresponsive
application cannot leave an unbounded capture running.

**REQ-F3-10** While a recording remains active, the application MUST send a
notification with a Stop action after 60 minutes and every 30 minutes
thereafter. When a reminder coincides with `MAX_RECORDING_MINUTES`, the
auto-stop notification MUST replace the reminder.

**REQ-F3-11** Full Meeting capture MUST rebase the system-audio and microphone
presentation clocks independently before mixing them. A valid source MUST NOT
be discarded merely because ScreenCaptureKit reports its timestamps in a
different clock domain from the other source.

**REQ-F3-12** The native helper MUST report per-source capture health while a
recording is active. If an expected source produces no callbacks for ten
seconds, stops producing callbacks for ten seconds, or loses a material share
or contiguous burst of frames during mixing, the tray MUST show a warning and
send a notification with a Stop action. A discard is material only after at
least 1,600 frames and either a one-percent captured-frame ratio or one
contiguous 1,600-frame run; isolated resampling-rounding trims MUST NOT warn.
An expected source that continues to arrive without signal for 90 seconds MUST
also warn. For system audio, count consecutive seconds since its most recent
signal or since capture began if no signal has arrived. A live warning MUST
clear after its condition recovers. A subsequent system-silence episode MUST
produce a new live notification.

**REQ-F3-13** Every successfully stopped native recording MUST retain final
per-source diagnostics in its recovery index and schema-v2 transcript metadata,
including callback count, captured frames, peak level, total discarded frames,
largest contiguous discarded run, and first/last callback timing. System audio
also retains the duration of its current silence. The diagnostics MUST also
retain bounded, name-only default input/output route changes with their elapsed
offsets. Unresolved warnings MUST determine final capture status; resolved
warnings MUST remain in bounded warning history without causing a final warning
notification. The application log MUST identify the meeting slug, capture mode,
warning state, history, and final diagnostics without recording audio content
or credentials.

**REQ-F3-14** Stopping one meeting and starting the next MUST NOT wait for the
previous meeting's conversion, local publication, transcription, backup, or
notes work. Optional work remains single-flight per meeting; Local inference
also serializes model loading across meetings and instances without blocking
the next recording.

### F4: Transcription

**REQ-F4-01** Transcription MUST default to Local and enabled unless explicitly
disabled. When ready, it MUST start for eligible new recordings after durable
local commit. Missing/corrupt local models MUST leave requested work pending
with a preparation action. Incompatibility and failures MUST retain the audio
and offer recovery without blocking recording completion or selecting cloud.

**REQ-F4-01a** Local recognition MAY read the optional private fixed file
`~/Library/Application Support/meeting-memory/transcription-profile.json` per job.
Absent profiles MUST preserve automatic language detection. Profiles MAY select
`en`, `es`, or `auto` by default and ordered case-insensitive title-substring rules,
and supply a bounded glossary composed into an ASR vocabulary prompt. An optional
`spanish_attendees` group MUST accept at most 64 nonblank exact names or aliases,
with at most 200 characters each. When that group and Calendar speaker candidates
are both nonempty, language MUST be Spanish only if every candidate is an exact
member after stripping surrounding whitespace and case-folding; any outsider
MUST select English. This attendee rule MUST override title/default language.
Missing candidates or an absent/empty group MUST retain title/default fallback.
Candidate names MUST remain local and MUST NOT be included in inference requests. The static
glossary SHOULD remain available when decoding windows reset, without enabling
conditioning on previous recognized speech. The reader
MUST reject symlink, non-regular, non-owned, non-private, oversized or invalid files
without processing meeting audio or logging profile content. Worker requests MUST
validate language and vocabulary options independently. Profile reads and inference
MUST remain local; title context MUST NOT enter speaker-identification requests.
Editing a profile MUST NOT automatically process completed meetings.

**REQ-F4-02** The application MUST write the schema-v2 `transcript.md` metadata
stub before any transcription work. Local artifact ownership and recording
completion MUST NOT depend on remote IDs. The completed owned `transcript.md`
is the transcript source of truth for review, search, Notes, and Backup.

**REQ-F4-03** Transcript turns MUST be formatted as
`**<Speaker Label>** (<HH:MM:SS>): <text>` in `transcript.md`. Consecutive segments
with the same displayed speaker MUST occupy one line, retaining the first
segment timestamp and every spoken text token in order. A different speaker MUST
start a new line; returning to a previous speaker after an interruption MUST stay
separate. Confirmation and relabeling MUST coalesce adjacent labels mapped to the
same displayed person without changing speaker identity or non-owned metadata.
Headings and other nonblank non-transcript content MUST remain intact and prevent
merging across them. Blank spacing between adjacent entries MAY be removed when
joining. Display turns MUST NOT be split at an arbitrary character limit; raw ASR
segments and word timing MUST remain unchanged.

**REQ-F4-04** Speaker labels produced by the selected backend (e.g. "Speaker A",
"Speaker B") MUST be preserved until a local speaker assignment is saved or
the detected labels are kept. Keeping all labels MUST leave `speaker_aliases`
empty, set `speaker_status` to `confirmed`, and allow Notes generation. The
application MUST prepare assignments in a background worker after successful
transcription, before sending the Transcript ready notification. It MAY fetch
Claude Haiku suggestions during preparation. For a newly completed transcript,
validated suggestions MUST be saved automatically when at most one substantive
speaker is unnamed. The app MUST fill the final name when existing assignments
leave exactly one eligible unused attendee in the resolved candidate list.
Otherwise it MUST preserve the last label. Review Speakers MUST be offered
when two or more substantive speakers still need names.
Historical Review Speakers or Correct Speakers actions MUST prepare on demand.
Clicking or reopening a prepared review MUST reuse its result, including an
empty/error manual fallback, without another provider request. A click during
preparation MUST join that pending worker. Changed review identity MUST reload
on a worker before presentation; the main thread MUST NOT call a provider.
The request MUST reuse the Notes Anthropic key and honor its current-session
pause. It MUST include only diarized local transcript text (at most 60,000
characters, normally at whole-utterance boundaries). A displayed turn exceeding
that allowance MAY supply bounded source-exact contiguous passages split at
whitespace boundaries for model input only; no words or speaker labels may be
invented. Long excerpts SHOULD retain useful
context for each detected voice rather than only a transcript prefix. It MUST
include relevant candidate names, and local
known-person descriptions. Calendar matching aliases/emails and frontmatter metadata (including local
paths, meeting dates, and provider transcript IDs) MUST NOT be sent for identification.
Named Calendar candidates MUST remain eligible without a `KNOWN_SPEAKERS`
profile; missing profiles MUST NOT block suggestions for other candidates.
Exact local roster names or matching aliases/emails MAY resolve stored
candidates to canonical names. Ambiguous matches and unresolved email-only
candidates MUST stay local and MUST NOT block direct proposals for other names.
If any candidate remains unresolved or the bounded excerpt omits a detected
speaker label, elimination MUST be disabled. Suggestions
MUST accept only supplied labels and exact candidate names with an exact
evidence quote spoken by that label, reject ambiguous duplicate assignments,
and preserve existing manual selections. Proposals MUST distinguish direct
identification from elimination. Elimination MAY propose a single remaining
candidate only after all other candidates receive validated direct matches and
only one substantive speaker label remains. Provider elimination proposals
MUST have supporting conversation context. Local elimination after preparation
uses the unique unused attendee and preserves the diarized label when a single
eligible name is unavailable. Unknown fragments MUST stay unchanged. The review
MUST mark any provider elimination proposal explicitly and show a real same-label
utterance. Missing or invalid proposals, paused Notes, and provider failures
follow the same unassigned-speaker threshold. ASR confidence
MUST NOT be presented as speaker identity confidence. Prepared reviews and successful proposals MAY
be cached only in memory, bound to transcript text, labels, candidates, review
status/aliases, provider ID for local invalidation, and relevant roster context.
The fixed identification model MUST be `claude-haiku-5-5`, independently of
the configured Notes summary model. Identification requests MUST allow up
to 8,192 output tokens with low effort. A `max_tokens` stop reason MUST reject
the response before parsing, even if its partial JSON is valid, and preserve
manual review without an automatic provider retry.

**REQ-F4-05** Before execution, the application MUST atomically claim the
provider, opaque attempt ID, and running state, bound to the source audio and
meeting directory. Completion, failure, and retry MUST compare those identities
and reject stale results. `assemblyai_id` MUST remain optional and cloud-only,
null under Local and never a fabricated ID or failure sentinel. A cloud ID MUST
be persisted before eligible polling resumes.

Speaker proposal diagnostics are retained locally in
`~/Library/Logs/meeting-memory/app.log`: the meeting folder name, proposed
label/name, evidence quote (up to 2,000 characters, with truncation marked), and
whether validation accepted the proposal. JSON escaping keeps each diagnostic
on one log line. Raw provider responses and the full transcript are excluded.
For direct identification, the prompt requires a concise quote showing the
distinguishing identity signal rather than a generic acknowledgement.

Review Speakers always displays each speaker's longest line as a clue, alongside
any suggested-name evidence. Both clues remain visible in the scrollable review.

Incomplete speaker assignments return to Review Speakers with the selected names
and blank fields preserved, and identify the labels that still need a name.
A save failure also returns to review for correction, retry, or cancellation.
Unknown fragments stay unchanged when names are confirmed. They have no name
assignment controls, require no alias, and receive no identity suggestions:
they may contain different voices or noise. To keep another anonymous label
while naming the others, enter its exact text as the manual name. **Keep Speaker Labels** keeps
all labels. Notes start only after a successful confirmation.

**REQ-F4-06** Google Calendar attendees MAY populate `speaker_candidates`. Candidates SHOULD use the attendee's Calendar full name, except aliases explicitly configured in `KNOWN_SPEAKERS`. These candidates are hints for review and MAY be sent for unconfirmed Speaker
Identification suggestions under REQ-F4-04.

**REQ-F4-07** `meeting-memory relabel <meeting-folder>` MUST apply `speaker_aliases` from `transcript.md` deterministically by code, without using an LLM or re-transcribing audio.

**REQ-F4-08** **Configuration › Known Speakers...** MUST offer a standalone
local roster editor independent of Calendar enablement or its Save action,
including names-only access during setup. It MUST offer explicit import from
at most 20 confirmed named transcripts within the latest 200 meeting folders,
with the included/scanned counts disclosed. Within the existing quote bounds,
selection SHOULD favor substantive work passages and balance recent meetings per
person instead of exhausting the allowance on opening smalltalk. Each metadata read MUST be bounded
to 2 MiB and reject symlink/non-regular artifacts. Kept anonymous labels,
unreviewed transcripts, foreign artifacts, and schema-v2 aliases without explicit
confirmation MUST NOT supply identities. Imported names MUST be exact confirmed
values, with no fuzzy matching, inferred identity, or guessed Calendar aliases.
Existing entries, descriptions, and match aliases/emails MUST remain in the draft
unless the user explicitly edits them; ordinary editing MUST NOT reimport deleted
history. Duplicate/case-only names MUST require explicit correction.

**REQ-F4-09** The empty-roster runtime MUST offer onboarding once when usable
confirmed history exists. After successful speaker confirmation and the Notes
start attempt, new confirmed names MAY trigger an addition offer. Offers MUST be
suppressed persistently per name, with private atomic state and sanitized failures;
no repeated offer or failure modal may interrupt an unrelated draft. Neither
startup nor an offer MUST make a topics provider request. Topic suggestions MUST
require an explicit disclosed action, use the existing Notes key and current
pause, and fixed Haiku 5.5 low effort. Only confirmed per-person names and their
own excerpts MAY be sent, capped at 4,000 quote characters per person and 60,000
total with a fair per-person budget. Calendar matches, transcript frontmatter,
and audio MUST stay local. Descriptions MUST be editable and at most 300
characters, accepted only for a unique supplied name with an exact quote from
that person's supplied text. Failure or unavailable/paused Notes MUST preserve
the usable names-only draft.

**REQ-F4-10** Cancel MUST leave preferences and meeting files unchanged. Save
MUST compare-and-swap only `KNOWN_SPEAKERS` against the captured preference
snapshot, preserving capability enablement, secret references, and unrelated
settings. A concurrent edit MUST fail without overwriting it. Saved empty rosters
MUST take precedence over stale startup values in subsequent editing. Saving MUST
report the restart required for effective runtime settings, without pausing Notes
already started. Process-environment overrides retain their existing precedence.

**REQ-F4-11** Local MUST use
`mlx-community/whisper-large-v3-turbo-asr-fp16` revision
`624c19c9af5603fa73b83bce14d4aeea96156d18` for recognition and
`mlx-community/Nemotron-3-Diarization` revision
`59ed2dbfc1346dcea9d423c71306a3a2499c568f` for diarization. Whisper MUST request
word timestamps, `condition_on_previous_text=False`, automatic language
detection, and `task="transcribe"`. It MUST preserve the spoken language rather
than translate. English is required; English and Spanish execution/text
preservation MUST be included in hardware validation. These checks do not
establish universal multilingual accuracy.

**REQ-F4-12** Native **Prepare Local Models...** controls MUST explicitly start
preparation, reuse validated standard cached weights, download missing content,
and verify the pinned manifest before readiness. Show measured progress or an
indeterminate phase, Cancel, and actionable retry on a worker. Startup and
doctor MUST NOT download or load weights. Preparation changes readiness only;
processing pending or failed meetings requires the separate explicit retry
action. Cancellation MUST preserve shared weights.

**REQ-F4-13** Local execution MUST require native arm64 macOS on Apple Silicon,
Metal, and an available runtime. Incompatible systems MUST remain installable
without MLX and report an action without enabling cloud. Preparation, decode,
and inference MUST stay off the UI thread. Model loading/downloads MUST be
single-flight across instances. Short-lived inference children MUST receive a
minimal allowlisted environment without inherited credentials, close unrelated
descriptors, and release locks, private temporaries, and child resources after
completion, cancellation, or failure. Inference MUST run offline without
telemetry. Meeting content MUST NOT enter child arguments or worker logs.

**REQ-F4-14** Decode only validated source snapshots through AVFoundation to
private mono 16 kHz PCM without system FFmpeg or reopening the original mutable
meeting path. Align words by greatest positive overlap with diarization turns,
with stable tie-breaking and half-open zero-duration handling. Preserve all
text, use Unknown for gaps, retain segments without word timing, and reject
invalid/non-finite timestamps. Complete diarization failure MUST fail the job
without partial transcript publication, review, or automatic Notes. Anonymous
labels MUST NOT imply identities; overlapping speech remains a limitation.

**REQ-F4-15** AssemblyAI MUST require explicit provider choice and versioned
consent before submit, polling, or retry. The native notice MUST describe audio
leaving the Mac and the plan/contract/account-control boundary. It MUST explain
free-plan model improvement without opt-out, explicit paid-account opt-out
without automatic exclusion, and future-request-only effect. The app MUST NOT
assert the account's actual opt-out setting. Cancel MUST change no selection or
permission. Official sources verified 2026-10-27 are
[model-improvement opt-out](https://www.assemblyai.com/docs/faq/how-to-opt-out-of-data-sharing-for-our-model-improvement-program)
and [data controls](https://www.assemblyai.com/docs/data-controls).

**REQ-F4-16** `TRANSCRIPTION_PROVIDER` and `ASSEMBLYAI_CONSENT` MUST accept only
app preferences and actual process overrides. Legacy `.env` and imports MUST
ignore them. Existing AssemblyAI keys/references MUST be preserved but remain
inert without selection and consent. Saving a provider MUST pause new jobs and
require restart. Restart and preparation MUST NOT process historical work;
successful transcriptions MUST remain terminal.

### F5: Summarization

**REQ-F5-01** When Notes is `ready`, summarization MUST start automatically
after `speaker_status` is confirmed by automatic assignment or manual review.
When Notes is unavailable,
the reviewed transcript MUST remain complete and the Notes state MUST offer
setup/retry without blocking it. `meeting-memory summarize <meeting-folder>`
MUST remain available as a manual backfill/retry command for confirmed
transcripts.

**REQ-F5-07** Automatic assignment and manual review MUST use the same local
speaker confirmation and Notes flow. The former Automatic Notes from Calendar
attendees toggle MUST be absent and its saved `NSUserDefaults` flag ignored.
A transcript confirmed with kept labels MUST accept
one later full alias map (REQ-F4-04), listed under **Debugging › Correct
Speakers**, after which Notes regenerate. The configured Notes model MUST
remain independent of the fixed speaker-identification model.

**REQ-F5-02** The Claude prompt MUST instruct the model to produce output in a
strict format parseable into the exact sections selected by the effective
Notes profile. Section IDs and visible titles MUST come from trusted local
profile data rather than model-selected keys.

**REQ-F5-03** In the Classic profile, each action item MUST include at minimum
a task description. An owner name (extracted from context) SHOULD be included
when identifiable. A due date SHOULD be included only when explicitly
mentioned in the meeting.

**REQ-F5-04** Sections configured as Task checklist MUST be formatted as
GitHub Flavored Markdown task list items. The Classic profile uses
`- [ ] <owner>: <task>` or `- [ ] <task>` when no owner is identifiable.

**REQ-F5-05** The summarize command MUST write `notes.md` and MUST NOT modify `transcript.md`.

**REQ-F5-06** Notes generation MUST be configurable through
`SUMMARY_PROMPT_FILE` and the tray's **Configuration › Notes Customization...**
editor. The native workspace MUST offer the Classic profile, a Personal Focus
profile, and an Advanced section builder. A profile defines the report title,
ordered sections, each section's generation guidance, audience and Markdown
format, optional local metadata, and reusable user-entered fields. Required
fields, including the Personal Focus profile's **Your name**, MUST prevent an
invalid save. General AI guidance MUST remain separate from the section recipe.
If it contains `{transcript}`, the app MUST replace the placeholder with the
clipped transcript; otherwise it MUST append the transcript. The local report
layout and versioned profile metadata MUST NOT be sent to Anthropic or exposed
as raw storage markers in the standard UI. A saved UI change MUST apply to the
next notes generation without an app restart.
The app-managed default destination MUST be
`~/Library/Application Support/meeting-memory/prompts/summary.md` in both
checkout and bundled execution; the repository's `prompts/summary.md` is a
read-only built-in template, not personal state.

### F6: Local Storage

**REQ-F6-01** The application MUST create a meeting directory at `$MEETINGS_DIR/<slug>/` for every completed recording session, where `$MEETINGS_DIR` defaults to `~/Meetings`.

**REQ-F6-02** The meeting slug MUST follow the format `YYYY-MM-DD_HH-MM_<title-slug>` where:
- `YYYY-MM-DD_HH-MM` is the recording start time in local time
- `<title-slug>` is the calendar event title lowercased, with spaces replaced by hyphens, non-alphanumeric characters stripped, and truncated to 40 characters

**REQ-F6-03** Two closed, readable files MUST be durably committed to each meeting directory before optional network work:
- `recording.m4a`: the audio file (M4A/AAC format)
- `transcript.md`: a schema-v2 metadata stub that becomes the source-of-truth transcript when transcription succeeds

**REQ-F6-03a** The application MUST assemble both files in an app-owned staging
directory on the `MEETINGS_DIR` filesystem and atomically rename the completed
directory into its final collision-safe path. It MUST NOT expose a partially
committed final directory.

**REQ-F6-03b** `notes.md` MAY be generated later from the structured sections
in the effective Notes profile after speaker aliases are confirmed. Its
visible Markdown body MUST contain only the configured sections, in order.

**REQ-F6-04** `transcript.md` MUST contain a YAML frontmatter block (between `---` delimiters) as its first section, containing the fields specified in Section 6.1. Before transcription, its body MUST explain the local job state without raw provider exceptions.

**REQ-F6-05** `notes.md` MUST preserve the fixed owned frontmatter and render
its body from the validated local Notes profile. The profile-backed layout MUST
contain `{sections}` exactly once. The built-in Classic profile MUST render
`## Summary`, `## Decisions`, and `## Action Items` in that order. Other
profiles MAY use one to eight independently configured sections. Empty results
MUST render `_None identified._`. Existing legacy three-field layouts remain
readable for compatibility.

**REQ-F6-06** The application MUST update the `b2_audio`, `b2_transcript`, and `backup_status` frontmatter fields after a successful B2 upload (see F7).

**REQ-F6-07** The application MUST NOT delete or overwrite a meeting directory once created. If a slug collision occurs (same timestamp + title), it MUST append `-2`, `-3`, etc.

### F7: B2 Backup

**REQ-F7-01** With optional Backup enabled and configured, the schema-v2 automatic policy MUST
upload exactly `recording.m4a` and `transcript.md` for eligible Meeting
Memory-owned meetings. `notes.md` is excluded unless a future separate opt-in
expands the disclosed scope. A failed upload MUST NOT block local completion;
missing or disabled Backup routes the app to setup before recording.

**REQ-F7-02** The B2 object key MUST follow the pattern: `meetings/<slug>/<filename>`.

**REQ-F7-03** B2 upload MUST NOT block the recording-saved notification. The
local-commit worker MUST enqueue the typed `RecordingCommitted` event after the
atomic commit and before any B2 attempt; the tray main thread renders the exact
REQ-F9-04 notification from that event.

**REQ-F7-04** If a B2 upload fails, the application MUST retry up to 3 times with exponential backoff (2s, 4s, 8s). After 3 failures, it MUST set `backup_status: failed`, retain local artifacts, and offer retry. When safely updating an existing legacy artifact, migration MAY preserve its legacy `b2_status`; new schema-v2 artifacts MUST NOT write that field.

**REQ-F7-05** The **Retry Pending B2 Backups** tray menu item MUST scan Meeting Memory-owned directories for `backup_status: pending | failed` and re-attempt upload. It MUST continue to recognize missing or `upload_failed` legacy `b2_status` during migration.

**REQ-F7-06** The application MUST NOT upload any file from `$MEETINGS_DIR`
that was not created by Meeting Memory. Schema-v2 ownership is identified by
`created_by: meeting-memory` and a supported `schema_version`, not by
`assemblyai_id`. Legacy ownership detection remains supported during migration.

**REQ-F7-07** `succeeded` is terminal for Transcription. For Backup only, if
the current content revision differs from `backup_uploaded_revision`,
`succeeded` MUST transition to `pending`, including while Backup is disabled.
If enabled, new-record workflow changes MAY re-enqueue automatically. If
disabled, pending work stays visible and MUST NOT run. Re-enabling Backup MUST
NOT auto-scan historical meetings; **Retry Pending B2 Backups** is the explicit
backlog action.

**REQ-F7-08** The Backup revision MUST be lowercase SHA-256 over the exact
`recording.m4a` bytes plus normalized `transcript.md`, using the domain-separated
length-framed algorithm in `docs/local-first-contract.md`. Normalization MUST
exclude only `backup_status`, `b2_audio`, `b2_transcript`, and
`backup_uploaded_revision`. Changes only to those fields MUST NOT re-enqueue.

**REQ-F7-09** A Backup worker MUST capture revision `R` and a matching immutable
audio/transcript snapshot. It MUST record `succeeded` and
`backup_uploaded_revision: R` only after both snapshot objects upload and the
current revision still equals `R`. If content changed it MUST leave the job
`pending`, automatically re-enqueueing only while Backup remains enabled.

**REQ-F7-10** Disabling Backup during `running` MUST prevent new requests and
retries. An in-flight request MAY finish to the next safe boundary. A complete
snapshot records its result subject to REQ-F7-09; a partial snapshot returns to
`pending`. Disabling Backup MUST NOT delete remote objects.

### F8: Tray Menu and Sidebar

> The runtime surface has two parts (`docs/features/sidebar.md`): the native
> menu below, opened by a left- or right-click on the menu bar icon, and the
> compact floating sidebar that holds only the record, screenshot, hide, and quit
> buttons (REQ-F8-13 – REQ-F8-17). The setup tray shown before Recording Core
> is configured keeps its plain dropdown unchanged.

**REQ-F8-01** The app menu MUST contain the following items, in order:

```
● Meeting Memory                  (app title, non-interactive)
─────────────────
▶ Start Recording                 (or ■ Stop Recording · <HH:MM> while active)
─────────────────
Show Sidebar                      (or Hide Sidebar while the panel is visible)
─────────────────
Recent Meetings                   (section header, non-interactive)
  <date> · <title>  ×3           (one item per recent meeting, most recent first)
─────────────────
Open Meetings Folder
─────────────────
Configuration                      (hover submenu)
  Audio Mode
  Recording Core…
  Transcription…
  Prepare Local Models…
  Backup…
  Calendar…
  Known Speakers…
  Notes…
  Notes Customization…
  Authorize Google Calendar…
  Import Legacy Configuration…
  Hide sidebar while recording
Debugging                          (hover submenu)
  Pending Meeting Tasks (<count>)
  Correct Speakers (<count>)        (when present)
  <capability>: <state>  ×5       (after a readiness check)
  Interrupted Recordings (<count>)  (when present)
  Find Legacy Recordings…
  Retry Pending B2 Backups
  Retry Pending or Failed Transcriptions
  Check Setup & Dependencies
  Test macOS Notifications
Quit
```

The sidebar panel (REQ-F8-13) MUST contain exactly four icon buttons with
tooltips and no text labels: record/stop, screenshot (REQ-F12), hide, and quit.

**REQ-F8-02** Clicking a **Recent Meetings** item MUST open the corresponding meeting directory in Finder (not the `transcript.md` file directly, so the user can see all artifacts).

**REQ-F8-03** The **Recent Meetings** list MUST show at most 3 entries. If there are no meetings, the section MUST show `No meetings yet`.

**REQ-F8-04** The **Recent Meetings** list MUST be rebuilt from the filesystem each time the menu is opened (not cached in memory).

**REQ-F8-05** **Open Meetings Folder** MUST open `$MEETINGS_DIR` in Finder.

**REQ-F8-06** **Configuration** MUST expose one native form per capability.
Forms show only app-owned values, keep generic secrets blank in secure fields,
separate app intent from value-free process/legacy provenance, and require the
capability's egress disclosure before enabling or returning an explicit disable
to compatibility mode.

**REQ-F8-07** If recoverable temporary recordings are found, **Debugging** MUST show an **Interrupted Recordings** section with one action per recoverable item.

**REQ-F8-08** **Retry Pending or Failed Transcriptions** MUST use an explicit
provider-confirmed action to scan owned meetings with pending or failed durable
Transcription state. It MUST NOT retry successful transcriptions or trigger
Backup. Preparation and restart MUST NOT invoke this action automatically.

**REQ-F8-09** **Check Setup & Dependencies** MUST rerun doctor-lite checks and surface the result through a notification and tray setup items.

**REQ-F8-10** **Test macOS Notifications** MUST send a local notification for validating macOS notification behavior.

**REQ-F8-11** **Configuration › Notes Customization...** MUST open a native
workspace for the effective `SUMMARY_PROMPT_FILE`. Templates and Advanced MUST
be separate views. Templates MUST offer Classic and Personal Focus recipes;
the latter MUST collect a required **Your name** value. Advanced MUST support a
report title, one to eight ordered sections, per-section title/guidance/audience
/format, local metadata toggles, separate general AI guidance, and a live
preview without showing app-owned storage markers. The workspace MUST allow
restoring Classic, reject incomplete required fields or empty guidance, and
show the file updated after saving.

**REQ-F8-12** **Configuration** and **Debugging** MUST be native hover submenus of the app menu. Audio modes and user-editable settings MUST live under **Configuration**; pending meeting tasks, speaker corrections, readiness results, interrupted recordings, backup/transcription retry, setup checks, and test notifications MUST live under **Debugging**, not at the menu root. Debugging actions MUST use explicit labels and native hover help that describes their scope.

**REQ-F8-13** A left-click and a right-click on the menu bar icon MUST both open the REQ-F8-01 menu through the ordinary status item menu; the app MUST NOT depend on `rumps` internals for click handling. The sidebar panel MUST be as small as its four buttons allow (44 × 166 pt vertical, 170 × 44 pt horizontal, plus a timer slot while recording) with rounded 14 pt corners.

**REQ-F8-18** The pre-meeting notification's **Record** action MUST also open the meeting link. Recording-lifecycle messages (saved, transcript ready, notes generated, transcription failed, meeting ending) are delivered as macOS notifications with their actions; the sidebar shows no status text.

**REQ-F8-14** The sidebar is not an entry point while idle. When Calendar detects an upcoming meeting, it MUST show the sidebar beside the meeting-start notification; ad-hoc starts and manually reopened sidebars do not trigger an additional auto-show. **Hide sidebar while recording** (Configuration submenu) MUST suppress the Calendar-triggered show for the session. The panel MUST hide once capture stops and MAY be hidden sooner with its hide button; the status-bar timer remains the persistent recording indicator.

**REQ-F8-15** The panel MUST be draggable and MUST snap to the left-center, right-center, top-center, or bottom-center of the screen when one of the panel's edges is released within 64 pt of the matching screen edge, free-floating otherwise. A snapped panel MUST stay snapped unless released more than 160 pt clear of its edge. Left/right anchors render the vertical button stack; top/bottom anchors (and free-floating) render the horizontal button row.

**REQ-F8-16** Panel position and anchor MUST persist across launches via `NSUserDefaults`; visibility MUST NOT: the panel starts hidden on every launch.

**REQ-F8-17** The panel MUST float above other windows on every Space and full-screen app without activating Meeting Memory, and MUST be excluded from screen capture and screen sharing.

### F9: Completion Notification

**REQ-F9-01** Only after `transcription_status` becomes `succeeded`, the
application MUST enqueue a typed `TranscriptReady` event. The tray MUST start
background speaker-review preparation and wait for typed `SpeakerReviewReady`
before sending this separate macOS notification:

- Title: `"Transcript ready"`
- When at least two substantive speakers need names, the body is
  `"<meeting-title> · review speakers"` and **Review Speakers** opens the cached review.
- After successful automatic assignment, the body is `"<meeting-title>"` and
  **Open** reveals the meeting folder.

Preparation MUST finish before Review Speakers appears in the notification or
the pending tasks menu. Clicking a prepared review MUST reuse its result,
including empty or failed proposals. Notes generation follows saved speaker
confirmation and successful generation updates local state silently.

**REQ-F9-02** Recording-save state updates and actionable transcript-ready
notifications MUST be independent of Backup state or completion.

**REQ-F9-03** When `transcription_status` becomes `failed`, the worker MUST
enqueue typed `TranscriptionFailed`; the tray main thread MUST render this
mandatory notification without any worker UI call:
- Title: `"Transcription failed"`
- Body: `"<meeting-title> · audio saved locally"`
- Action button: `"Open"`: opens the meeting directory in Finder

**REQ-F9-04** Immediately after audio and metadata are atomically committed,
the worker MUST enqueue `RecordingCommitted`. The tray MUST refresh local state
without a success notification. Routine successful operations remain silent;
failures and requests for user input (including speaker review and recording
reminders) retain notifications. Explicit notification tests remain available.

### F10: Local macOS App Wrapper and Login Item

**REQ-F10-01** The application MUST provide commands to install, reload, open, and quit a clickable local app bundle at `~/Applications/Meeting Memory.app`.

**REQ-F10-02** The local app bundle MUST run the current checkout with the selected Python executable and `PYTHONPATH=src`.

**REQ-F10-03** The local app bundle MUST be configured as a menu-bar/background app (`LSUIElement`) and include the Meeting Memory icon asset.

**REQ-F10-04** The application MUST provide commands to install and uninstall a LaunchAgent at `~/Library/LaunchAgents/com.meeting-memory.app.plist` so the menu-bar app can start at login.

**REQ-F10-05** The LaunchAgent MUST run the current checkout as a background process and write stdout/stderr to `~/Library/Logs/meeting-memory/`.

### F11: Local Search, Recovery, and Retry

**REQ-F11-01** The CLI MUST expose `meeting-memory search <query>` to perform case-insensitive full-text search across Meeting Memory-owned `transcript.md` files.

**REQ-F11-02** Search results MUST include the meeting date, title, markdown path, and a short excerpt.

**REQ-F11-03** The retry-processing flow MUST use durable
`transcription_status` to identify pending or failed work. During migration it MUST also
recognize legacy failure sentinels without writing new sentinels.

**REQ-F11-04** Recovered recordings MUST be converted from staging/legacy temp
WAV to M4A and committed through the same local path as stopped recordings.
Legacy system-temp discovery is local-only and once per migrated profile; no
provider work starts until the user explicitly chooses recovery. Source temp
data is removed only after the atomic local commit succeeds.

---

### F12: Screenshots

**REQ-F12-01** While a recording is active, the sidebar's camera button and
the global shortcut **⌥⇧S** MUST capture the main display as a PNG and file it
with that recording. Without an active recording the app MUST notify
`"No active recording"` and capture nothing.

**REQ-F12-02** Screenshots taken before the meeting directory exists MUST be
staged under `$MEETINGS_DIR/.meeting-memory-staging/screenshots/` on the same
filesystem and moved into the meeting directory when its local commit
publishes it (also for a recovered recording committed later).

**REQ-F12-03** A meeting with exactly one screenshot MUST hold it directly in
the meeting directory; a meeting with two or more MUST hold them in a
`screenshots/` subfolder. File names MUST carry the capture index and the
offset into the recording (`screenshot-01-at-05m12s.png`).

**REQ-F12-04** The shortcut MUST be registered through the Carbon hot-key API
so it needs no Accessibility or Input Monitoring grant; registration failure
MUST be logged and MUST NOT disable the sidebar button.

## 5. Non-Functional Requirements

### 5.1 Performance

**REQ-NF-01** The tray menu MUST open and render within 300ms at all times, including during active recording or background pipeline processing.

**REQ-NF-02** All network calls (Google Calendar, AssemblyAI, Anthropic, B2) MUST run on background threads and MUST NOT execute on the main thread.

**REQ-NF-03** Audio capture MUST introduce no more than 100ms of latency between real-world sound and write to the app-owned staging buffer.

### 5.2 Reliability

**REQ-NF-04** If the application crashes during recording, partial audio in
app-owned staging MUST be discoverable from the tray on restart. If the user
selects recovery, the application MUST perform the normal atomic local commit
and enqueue only jobs currently configured for that explicit recovery.

**REQ-NF-05** The application MUST preserve local audio and a usable sanitized
job state when any transcription backend fails. Missing/corrupt local models
remain pending with recovery. AssemblyAI and Anthropic calls MUST use explicit
retry/backoff where safe for transient failures and rate limits; an ambiguous
remote submission MUST NOT be duplicated.

### 5.3 Security and Privacy

**REQ-NF-06** OAuth tokens for Google Calendar MUST be stored in the macOS Keychain using the `keyring` Python library. They MUST NOT be written to `.env` or any plain-text file.

**REQ-NF-07** The `.env` file MUST be listed in `.gitignore`. The repository MUST NOT include any real credentials.

**REQ-NF-08** App-owned B2 secret values MUST be read from macOS Keychain in
the progressive-configuration target. Legacy `.env` and process-environment
sources remain supported with the names and precedence in REQ-EXT-15 and the
local-first contract. Credentials MUST NOT be logged, displayed, or included in
error messages.

**REQ-NF-09** Local recognition and diarization MUST send no meeting content
externally. Explicit model preparation may download weights from Hugging Face.
Required B2 Backup sends audio/transcripts, and enabled Anthropic suggestions
and Notes send bounded transcript context, including pre-review suggestions.
The app MUST NOT claim whole-application offline execution or confidentiality.
B2 objects MUST NOT be public. No presigned URLs are generated or shared in v1.

### 5.4 Compatibility

**REQ-NF-10** Recording Core MUST run on macOS 15 (Sequoia) or later on Intel
and Apple Silicon. Local transcription requires native Apple Silicon arm64 with
Metal; unsupported local execution MUST NOT disable Recording Core or activate
cloud transcription.

**REQ-NF-11** The application MUST NOT depend on any paid macOS feature or third-party subscription beyond the services listed in Section 3.

**REQ-NF-12** The Python application MUST be distributable as a `pip install`
from a Git URL. The repository MAY contain native-helper source and a pinned
third-party source recipe that setup compiles for the current Mac, but MUST NOT
commit a prebuilt third-party executable. The standalone app artifact MAY
bundle the separately built minimal LGPL audio encoder together with its
license and exact source/relinking information. Static UI assets such as the
app icon MAY be stored in the repository.

### 5.5 Observability

**REQ-NF-13** The application MUST write structured logs to `~/Library/Logs/meeting-memory/app.log` using Python's standard `logging` module at INFO level by default.

**REQ-NF-14** Each stage MUST emit a start/completion log with meeting slug and
elapsed time in lifecycle order: record, local-commit, then any configured
local decode/inference, consented AssemblyAI upload/poll, summarize, or
b2-upload work. Local worker logs MUST exclude meeting audio/text and secrets.

### 5.6 Agent-Handleability

**REQ-NF-15** The structural tests in `tests/test_structure.py` MUST pass on every commit. The layering, SDK-containment, UI-containment, file-size, and required-module rules of §7.5–§7.6 are enforced mechanically, not by convention.

**REQ-NF-16** The doctor preflight (`python -m meeting_memory.doctor`) MUST report capability readiness and failures with a concrete fix. Its default exit status MUST follow REQ-LF-04; optional configuration checks remain informational unless an explicit integration check is requested.

**REQ-NF-17** Layer boundaries (§7.5) MUST be import-enforced: external SDKs only under `repo/`, `rumps` only under `ui/`, and no imports pointing "upward" in the layer order.

**REQ-NF-18** `AGENTS.md` and `ARCHITECTURE.md` MUST exist and be kept current. `AGENTS.md` is the read-first control surface for any agent or contributor, and `CLAUDE.md` MUST be a thin pointer to it.

**REQ-NF-19** No source file MAY exceed 300 lines; modules approaching the limit MUST be split by responsibility.

---

## 6. Data Models

### 6.1 transcript.md Frontmatter Schema

```yaml
---
schema_version: 2                # integer, local artifact schema
created_by: meeting-memory       # stable local ownership marker
id: <meeting-slug>               # string, matches directory name
date: <ISO-8601 datetime>        # recording start time, local timezone
duration_minutes: <integer>      # rounded to nearest minute
calendar_title: <string>         # from Google Calendar event, or "Untitled"
participants: [<string>, ...]    # speaker labels, or mapped speaker names when configured
assemblyai_id: <string | null>   # cloud only; null for Local
transcription_provider: local | assemblyai | null
transcription_attempt_id: <opaque-string | null> # claimed atomically before execution
transcription_status: not_requested | pending | running | succeeded | failed
speaker_candidates: [<string>, ...] # Calendar-derived known-speaker hints
speaker_aliases: {<label>: <name>}  # user-confirmed local aliases
speaker_status: not_available | needs_review | confirmed
b2_audio: <string | null>        # B2 object key, null until upload succeeds
b2_transcript: <string | null>   # B2 object key, null until upload succeeds
backup_status: not_requested | pending | running | succeeded | failed
backup_uploaded_revision: <sha256 | null> # last fully uploaded content revision
---
```

`transcription_status` and `backup_status` are per-meeting job states, not
capability readiness. Their transition graph is canonical in
`docs/local-first-contract.md`. New schema-v2 artifacts MUST NOT write
`b2_status`; compatibility readers still accept that legacy field while using
`backup_status` for new orchestration. Raw provider exceptions MUST NOT be
stored in user-facing transcript text.
`speaker_status` is `not_available` in the initial stub and changes to
`needs_review` only after diarized speaker labels exist.
`backup_uploaded_revision` is computed without a manifest using REQ-F7-08. Its
own value and the other Backup bookkeeping fields are excluded from the hash.

### 6.2 transcript.md Body Structure

```markdown
# Transcript

**Date:** <human-readable date and time>
**Duration:** <N> minutes
**Participants:** <comma-separated speaker labels>

**Speaker A** (0:00:05): <text>
**Speaker B** (0:00:12): <text>
…
```

### 6.3 Classic notes.md Body Structure

```markdown
# Meeting Notes

**Source:** transcript.md

## Summary

<paragraph generated by Claude, or "_Summarization skipped._">

## Decisions

- <decision 1>
- <decision 2>
(or: _None identified._)

## Action Items

- [ ] <Owner>: <task>
- [ ] <task with no identified owner>
(or: _None identified._)
```

### 6.4 B2 Object Layout

```
meetings/
  <slug>/
    recording.m4a
    transcript.md
```

No additional manifest file. The `transcript.md` frontmatter serves as the per-meeting index record.

### 6.5 Local Directory Layout

```
$MEETINGS_DIR/            (default: ~/Meetings)
  <slug-1>/
    recording.m4a
    transcript.md
    notes.md              (optional, after summarize)
    screenshot-01-at-05m12s.png   (when exactly one screenshot was taken)
  <slug-2>/
    recording.m4a
    transcript.md
    screenshots/          (when two or more were taken)
      screenshot-01-at-02m30s.png
      screenshot-02-at-14m07s.png
  …
```

Screenshots are staged under `.meeting-memory-staging/screenshots/` until the
meeting directory is published (F12).

---

## 7. System Architecture

### 7.1 Component Map (layered)

The codebase is organized into five strictly-ordered layers under `src/meeting_memory/`, plus cross-cutting modules. The layering exists so boundary rules are **mechanically enforceable** (§7.5–§7.6): every component maps to exactly one layer. This supersedes the flat component list of SPEC v0.1: the same components are preserved, regrouped into layers.

| Layer | Package | Components (file → responsibility) |
|---|---|---|
| **types** | `types/` | `capabilities.py` (`Capability`, `CapabilityState`, `CapabilityStatus`, `MeetingJobState`, `ReadinessReport`) · `configuration.py` / `configuration_resolution.py` (Phase 4 allowlists, secret references, fixed consumer scopes, issues, enablement, and value-free provenance) · `meeting.py` (`MeetingMeta`, slug helpers-as-data) · `transcript.py` (`TranscriptResult`, `TranscriptSegment`) · `notes_profile.py` (profile, section, audience, format, and reusable-field boundary data) · `summary.py` (`SummaryResult` with legacy values or generated profile sections) · `events.py` (UI events emitted to the tray: `MeetingDetected`, `NotifyEvent`, `RecordingStateChanged`). Pure data: **no SDK imports, no cross-layer imports.** |
| **config** | `config/` | Capability-scoped settings, typed schema, pure precedence resolution, secret payload codec, `notes_profiles.py` presets/validation/codec, and `notes_template.py` parsing/validation for the private versioned Notes document; depends only on `types`. `settings.py` retains characterized legacy APIs. Source I/O and active composition stay in `service/`. |
| **repo** | `repo/` | Existing provider/native adapters plus `secret_store.py`, the generic immutable-generation Keychain adapter activated only through opaque preference references. `calendar_client.py` retains the compatible Google OAuth Keychain identity. **The only layer permitted to import external SDKs.** |
| **service** | `service/` | Existing local orchestration plus readiness, the private atomic preference store, and `configuration_loader.py` with its bounded source readers and fixed runtime/readiness/auth/search/summarize scopes. Calls `repo`, returns `types`; **no `rumps`, no SDKs.** |
| **ui** | `ui/` | `tray.py` (`rumps.App` subclass; menu state, action dispatch, notifications, status timer, `rumps.Timer` draining the event queue) · `setup_readiness.py` (background setup check + UI rendering) · `controller.py` (recording/pipeline/sync handoff) · `menu.py` (menu label helpers) · `submenus.py` (Configuration and Debugging menu composition) · `preferences.py` (minimal settings window) · `prompt_form.py` / `prompt_window.py` / `prompt_controller.py` plus profile page helpers (native template picker, Advanced section builder, and live preview) · `notes_prompt.py` (compatibility entrypoint) · `notifications.py` (rumps notification wrapper + fallback) · `title_prompt.py` (ad-hoc title prompt) · `macos.py` / `icons.py` (macOS UI helpers). **The only layer permitted to import `rumps`.** |
| *cross-cutting* | None | `__main__.py` (entrypoint; subcommands; logging; starts the capability-scoped runtime) · `doctor.py` (typed preflight renderer, §7.6) · `logging_config.py` (logs → `~/Library/Logs/meeting-memory/app.log`). |

### 7.2 Processing Sequence (Happy Path)

```
[User clicks Stop Recording]
        │
        ▼
Recorder.stop() → closes $MEETINGS_DIR/.meeting-memory-staging/<id>/recording.wav
        │
        ▼
LocalCommit.run(audio_path, meeting_meta)
  ├── Storage.write_audio(recording.m4a)
  ├── Storage.write_metadata_stub(transcript.md)  ← schema v2 + job states
  └── event_queue.put(RecordingCommitted)         ← typed boundary event
        │
        ▼
Tray main thread → refresh local state silently      ← first value is complete
        │
        ├── Transcription ready? enqueue pending job
        │     └── Selected backend: Local decode/infer or consented AssemblyAI upload/poll
        │           └── event_queue.put(TranscriptReady) on success
        │                 └── background SpeakerReviewFlow.prepare
        │                       └── SpeakerReviewReady → resolve assignments
        │                             ├── At most one unnamed: save and notify with Open
        │                             └── Two or more unnamed: offer Review Speakers
        │           └── event_queue.put(TranscriptionFailed) on failure
        └── Backup ready? enqueue pending job
              └── capture revision R/snapshot → upload → compare current R

[Automatic assignment or manual speaker review]
        │
        ▼
Tray saves speaker confirmation in transcript.md   ← local deterministic rewrite
        │
        ▼
Tray starts notes generation automatically
  ├── Summarizer.summarize(transcript)
  │       └── Claude API → SummaryResult
  └── Storage.write_notes_md(notes.md)

meeting-memory summarize <meeting-folder> remains available for manual
backfill/retry after speaker_status is confirmed.

The active runtime commits local metadata/audio before optional work. Legacy
characterization tests retain isolated compatibility APIs; they do not define
the current post-commit pipeline. Local inference is serial across meetings and
uses short-lived subprocesses without blocking the next recording.
```

### 7.3 Threading Model

- **Main thread**: `rumps` event loop (tray, menus, notifications)
- **Thread 1**: `CalendarWatcher` polling loop (daemon)
- **Native helper process**: ScreenCaptureKit/Core Audio callbacks, stream mixing, and incremental WAV writing
- **Local commit workers**: conversion, validation, atomic publication, and recovery cleanup
- **Optional workers**: independent per-meeting Transcription and Backup; Notes after speaker confirmation
- **Local inference subprocess**: serial Whisper/Nemotron execution with a cross-instance lock and teardown before release
- **Preparation workers**: explicit model checks/downloads and typed progress events

The `TrayApp` communicates with background threads via a thread-safe
`queue.Queue`. Background threads MUST NOT call `rumps` UI methods directly:
instead they enqueue `types/events.py` objects (including the target
`RecordingCommitted`, `TranscriptReady`, and `TranscriptionFailed` events), and a `rumps.Timer` on the
main thread drains the queue and performs **all** `rumps` calls. This rule is
mechanically enforced: `rumps` may be imported only under `ui/` (§7.6,
`test_rumps_only_in_ui`). Local commit and optional workers emit typed events;
only the tray renders the REQ-F9-04, REQ-F9-01, and REQ-F9-03 notifications.

### 7.4 Project File Structure

```
macos-meeting-notes/
  src/
    meeting_memory/
      __main__.py            # entrypoint; subcommands + logging; starts capability-scoped runtime
      doctor.py              # preflight checks (§7.6)
      logging_config.py      # logging → ~/Library/Logs/meeting-memory/app.log
      types/                 # boundary models: no SDKs, no cross-layer imports
        __init__.py
        capabilities.py
        meeting.py
        transcript.py
        summary.py
        events.py
      config/                # pydantic-settings; fail-fast validation
        __init__.py
        settings.py
      repo/                  # ALL external-SDK calls live here, nowhere else
        __init__.py
        b2_client.py         # boto3 S3 adapter
        transcription.py     # explicit consented AssemblyAI adapter
        local_transcription.py # Local MLX adapter
        local_models.py       # explicit preparation and local readiness
        summarizer.py        # Anthropic adapter
        calendar_client.py   # Google Calendar OAuth + Keychain
        native_audio.py      # native helper build/process adapter
        native/              # Swift ScreenCaptureKit/Core Audio helper source
        retry.py             # retry/backoff helper for external adapter calls
      service/               # orchestration; no rumps, no SDKs
        __init__.py
        readiness.py         # complete Recording Core + optional capability report
        readiness_integrations.py # isolated local checks for optional integrations
        storage.py
        markdown.py
        recorder.py
        pipeline.py
        calendar_watcher.py
        recording_context.py
        recovery.py
        processing_retry.py
        search.py
        speaker_mapping.py
        sync.py
        macos_app.py
        launch_agent.py
        assets/
          MeetingMemory.icns
      ui/                    # the only layer that imports rumps
        __init__.py
        tray.py
        setup_readiness.py   # background explicit check + typed UI handoff
        controller.py
        menu.py
        preferences.py
        notifications.py
        title_prompt.py
        macos.py
        icons.py
  tests/
    test_structure.py        # mechanical enforcement (§7.6): layering, SDK/UI containment, file size
    test_storage.py
    test_markdown.py
    test_transcription.py    (mocked)
    test_summarizer.py       (mocked)
    test_b2.py               (mocked)
    test_pipeline.py         (mocked)
  docs/
    blackhole-setup.md
    google-calendar-auth.md
    dev-workflows.md
    features/                # one doc per feature (recording, transcription, …)
      _template.md
  scripts/
    doctor.py                # thin wrapper → python -m meeting_memory.doctor
  AGENTS.md                  # authoritative agent control surface
  CLAUDE.md                  # thin pointer to AGENTS.md
  ARCHITECTURE.md            # layering + threading model
  Makefile                   # install / run / auth / doctor / app / launch-agent / lint / test / check
  README.md
  pyproject.toml             # canonical packaging (PEP 621, src-layout)
  requirements.txt           # convenience: `-e .`
  .pre-commit-config.yaml
  .env.example
  .gitignore
```

### 7.5 Layering & Boundary Rules

These rules make the codebase predictable for AI coding agents. They are not style guidance: each is enforced by a test in `tests/test_structure.py` (§7.6) or by a lint rule.

- **Downward-only dependencies.** The import direction is `types ← config ← repo ← service ← ui`. A module MUST NOT import from a layer above it. (`__main__`, `doctor`, `logging_config` are cross-cutting entrypoints and may import `config` / `service` / `repo`.)
- **SDK containment.** External Python SDKs (`boto3`/`botocore`, `assemblyai`, `anthropic`, `mlx`/`mlx_audio`,
  `huggingface_hub`, `googleapiclient`/`google.*`/`google_auth_oauthlib`) MUST be imported only within `repo/`. Every other layer reaches the outside world exclusively through `repo` adapter functions that take and return `types`.
- **UI containment.** `rumps` MUST be imported only within `ui/`. Background threads communicate with the tray through `types/events.py` + a thread-safe queue (§7.3).
- **Typed boundaries.** Functions crossing a layer boundary MUST accept and return declared `types` (dataclasses / pydantic models), never raw `dict`s.
- **File size.** Every `.py` file MUST stay under 300 lines; split by responsibility when approaching the limit.

### 7.6 Repository Conventions for AI Agents

A first-class design goal (alongside the user-facing app) is that **the
repository is easy for AI coding agents to read and modify**. These conventions
are independent of the desktop stack.

**Control surface & docs (progressive disclosure):**

- `AGENTS.md`: the authoritative control surface an agent reads first: repository map, the §7.5 invariants, the command set, the quality bar, and the recommended change workflow.
- `CLAUDE.md`: a thin pointer: "Follow AGENTS.md. Read order: AGENTS.md → ARCHITECTURE.md → docs/features/<feature>.md. Gate: `make check`."
- `ARCHITECTURE.md`: the layer diagram (§7.1), boundary rules (§7.5), and the threading model (§7.3).
- `docs/features/<feature>.md`: one doc per feature (inputs, outputs, threading, tests, related files), seeded from `docs/features/_template.md`; plus `docs/dev-workflows.md`.

**Mechanical enforcement: `tests/test_structure.py`** (AST / import-graph based, pure Python):

- `test_no_backward_imports`: no module imports a higher layer (enforces the §7.5 direction).
- `test_external_sdks_only_in_repo`: the SDK set is imported only under `repo/`.
- `test_rumps_only_in_ui`: `rumps` is imported only under `ui/`.
- `test_file_size_limits`: every `.py` file is ≤ 300 lines.
- `test_required_modules_exist`: the §7.1 component files are all present (an agent cannot silently drop one).

**Preflight: `python -m meeting_memory.doctor`** and the tray's explicit
**Check Setup & Dependencies** action render the same typed report from
REQ-LF-04. The report checks Recording Core requirements and each configured
integration independently; every problem says what is wrong and how to fix it.
The in-app check runs on a worker and returns a typed event to the main thread.
Normal app startup does not run readiness, provider, native-helper, or Google
OAuth-token probes. It may read only exact active generic Keychain references
needed by configured runtime capabilities. Readiness makes no provider network
request; configured Calendar may read its existing OAuth token from Keychain
only during the explicit check.

**Tooling & commands**: `ruff` (lint + format; rule `T20` forbids bare `print()`: use std `logging`), `pytest`, `pre-commit`. A `Makefile` exposes the predictable command set: `make setup | install | run | auth | doctor | install-macos-app | reload-macos-app | open-macos-app | quit-macos-app | install-launch-agent | uninstall-launch-agent | lint | format | test | check:structure | check`, where `check` = lint + tests + structure (the full gate `AGENTS.md` tells agents to run before finishing). The installed CLI also exposes `meeting-memory setup` and `meeting-memory search <query>`.

**Packaging**: `pyproject.toml` is canonical (PEP 621, src-layout,
console-script entrypoint, and `pip install` from a Git URL per REQ-NF-12). A
thin `requirements.txt` (`-e .`) supports the plain `python -m venv` + `pip`
path. Setup compiles the repository's Swift helper and the pinned minimal LGPL
AAC encoder for the current architecture; no prebuilt third-party executable
is committed. The generated local `.app` remains a wrapper around the checkout
and virtualenv. The standalone artifact bundles those two executables with the
encoder license and source offer, but is not a public release until Developer
ID signing and notarization pass.

---

## 8. Configuration Reference

Phase 4B actively resolves exact process-environment names, app-owned
preferences/activated generic Keychain references, legacy `.env`, and defaults
in that order, except `TRANSCRIPTION_PROVIDER` and `ASSEMBLYAI_CONSENT`,
which accept app/process sources only and ignore `.env` and import. A missing
provider selects enabled Local unless explicitly disabled. Existing legacy
credentials remain preserved; a key alone never selects cloud. A missing
preference document otherwise preserves the legacy path;
corrupt or unreadable preferences fail optional egress closed except for a
complete valid process override. Explicit disable masks legacy values. The
loader is read-only and scoped per consumer, and it does not construct a
provider or contact the network. Variables marked "Integration" below are
required only when that optional capability is enabled; missing groups are
reported as `unconfigured` and never gate Recording Core.

Phase 4C provides a digest-and-identity-bound migration engine with
explicit preview, capability selection, and typed confirmation. It never
imports process values or rewrites `.env`. Phase 4D provides redacted app-owned
edit models, immutable-secret/CAS activation, monotonic current-session egress
pause gates, and native disclosure, secure-entry, migration, prompt, and
Calendar-auth surfaces. Both runtime and setup trays expose the shared surface
explicitly. No reachable native UI action writes `.env`.

| Variable | Capability | Default | Description |
|---|---|---|---|
| `B2_APPLICATION_KEY_ID` | Backup | None | B2 key ID |
| `B2_APPLICATION_KEY` | Backup | None | B2 application key |
| `B2_ENDPOINT` | Backup | None | B2 S3 endpoint URL |
| `B2_REGION` | Backup | None | B2 region (e.g. `us-west-004`) |
| `B2_BUCKET_NAME` | Backup | None | Target B2 bucket |
| `TRANSCRIPTION_PROVIDER` | Transcription | `local` | App/process only; `local` or explicitly selected `assemblyai` |
| `ASSEMBLYAI_CONSENT` | Transcription | Not accepted | App/process only; `external-audio-v1` after explicit notice acceptance |
| `ASSEMBLYAI_API_KEY` | Transcription | None | Key for explicitly selected and consented AssemblyAI; never activates cloud alone |
| `ANTHROPIC_API_KEY` | Notes | None | Claude key for the `summarize` command |
| `ANTHROPIC_MODEL` | Notes | `claude-sonnet-5` | Summarization model override (OQ-5) |
| `SUMMARY_PROMPT_FILE` | Notes | `~/Library/Application Support/meeting-memory/prompts/summary.md` | Personal Notes instructions plus local Markdown layout; editable from **Configuration › Notes Customization...**. An explicit process or legacy override may select another path. |
| `KNOWN_SPEAKERS` | Calendar | `{}` | Optional JSON roster of speaker names, Calendar match aliases/emails, and a 300-character role/topics description; app-managed values live in the private Application Support preference document. |
| `GOOGLE_CALENDAR_CREDENTIALS_FILE` | Calendar | `credentials.json` | Path to OAuth client secrets |
| `GOOGLE_CALENDAR_ID` | Calendar | `all` | Calendar scope to watch: `all`, `primary`, or a specific calendar ID |
| `MEETINGS_DIR` | Recording Core | `~/Meetings` | Local directory for meeting files |
| `NOTIFY_MINUTES_BEFORE` | Calendar | `5` | Minutes ahead to send pre-meeting notification |
| `MAX_RECORDING_MINUTES` | Recording Core | `180` | Auto-stop active recordings after this duration |
| `CALENDAR_POLL_INTERVAL` | Calendar | `120` | Seconds between calendar polls |

---

## 9. Constraints and Assumptions

**C1** The user grants Meeting Memory the macOS Microphone and Screen & System Audio Recording permissions required by the selected mode.

**C2** A user who enables Calendar has a Google account and OAuth 2.0 client credentials. Recording Core has no Google dependency. The app provides a setup guide (`docs/google-calendar-auth.md`).

**C3** Local transcription uses local compute and cached weights without a
per-minute provider charge. Optional AssemblyAI, Anthropic, and B2 have their
own current provider pricing. Documentation MUST distinguish Local from those
external costs and link current pricing rather than imply a cloud charge for
every transcription.

**C4** Meetings that are not tracked in Google Calendar (ad-hoc calls, manual sessions) can still be recorded manually via the tray menu. The UI prompts for a title when no nearby calendar context exists; `"Untitled"` is the fallback.

**C5** The application may propose speaker names from Claude Haiku while
preparing review for named Calendar attendees with optional local profiles. It applies only
user-confirmed `speaker_aliases` from `transcript.md` with deterministic local code.

**C6** Recording and prepared Local inference can run without network after
required setup. Model preparation downloads missing weights explicitly. B2,
AssemblyAI when selected, Anthropic, and Calendar require network for their
respective operations. Use **Retry Pending B2 Backups** or **Retry Pending or
Failed Transcriptions** explicitly for existing work; preparation does not
process it.

---

## 10. Future Work (Out of Scope for v1)

| Feature | Notes |
|---|---|
| MCP server | Expose meetings as MCP resources for Claude Code and other clients |
| Automatic connectivity retry | Automatically run failed-processing retry when connectivity returns, instead of requiring the tray action |
| Rich diagnostics panel | Add observed calendars, next detected event, B2 object status, and log path to the current doctor/test-notification diagnostics |
| Auto-recording | Automatically start recording when a meeting app opens (requires macOS accessibility permissions) |
| Cross-machine sync | Restore local `~/Meetings/` from B2 on a new machine |
| Meeting calendar enrichment | Write summary bullet points back to the Google Calendar event description |
| Client-side encryption | Encrypt audio before B2 upload |
| Local audio retention policy | Optional purge of `recording.m4a` after a successful B2 upload, after a configurable age: see OQ-1 |

---

## 11. Resolved Decisions

All v0.1 open questions are resolved as of v0.2 (section retitled from "Open Questions").

| # | Question | Decision (v0.2) |
|---|---|---|
| OQ-1 | Keep `recording.m4a` locally long-term, or purge after B2 upload? | **Keep locally in v1; no purge.** REQ-F6-07 already forbids deleting meeting directories. A retention/purge policy is deferred to Future Work (§10). |
| OQ-2 | Expected B2 bucket retention policy for audio? | **No lifecycle policy shipped in v1.** Retention is left to the bucket owner as an ops choice and noted in the README. |
| OQ-3 | Watch multiple Google calendars, or one configured calendar ID? | **Watch all accessible calendars by default.** `GOOGLE_CALENDAR_ID=all` scans non-deleted calendars visible to the authenticated account; set `primary` or a specific calendar ID to narrow. |
| OQ-4 | Preferences as a native macOS window, or terminal config editor? | **Native settings UI.** Phase 4 stores non-secret values in app-owned preferences and secrets in Keychain while retaining read-only `.env` compatibility and explicit import. |
| OQ-5 | Is `claude-sonnet-5` right, or should the model be configurable? | **Use `claude-sonnet-5`** as the default, with optional `ANTHROPIC_MODEL` and `SUMMARY_PROMPT_FILE` overrides (§8, REQ-EXT-09, REQ-F5-06). The application leaves Sonnet's adaptive-thinking effort level at Anthropic's `high` default to prioritize complete notes. Speaker label display names are handled separately by per-meeting `speaker_aliases`. |


### Cancel an active recording

The menu bar menu offers **Cancel Recording…** while recording. The confirmation
defaults to **Keep Recording**. Choosing **Discard Recording** stops that capture
and deletes its temporary audio and recovery index, without saving a meeting,
transcribing, generating Notes, or backing it up. The confirmation applies only
to the session that was active when it opened. Stop Recording still saves normally.
