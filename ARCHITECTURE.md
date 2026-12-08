# Architecture

`macos-meeting-notes` is the repository for **Meeting Memory**, a Python
macOS menu bar application with strict layers under `src/meeting_memory/`.

The external repository/distribution name is `macos-meeting-notes`. The app name
remains `Meeting Memory`, the import package remains `meeting_memory`, and the
CLI remains `meeting-memory`.

## Layers

```text
types <- config <- repo <- service <- ui
```

| Layer | Package | Responsibility |
| --- | --- | --- |
| types | `types/` | Pure data models, UI events, and value-free configuration provenance. |
| config | `config/` | Capability-scoped settings, typed schema, pure precedence resolution, and isolated legacy validation. |
| repo | `repo/` | External service, hardware, and Keychain adapters. |
| service | `service/` | Local behavior, orchestration, and private app-owned filesystem stores. |
| ui | `ui/` | `rumps` status item and menu (Start/Stop Recording first) plus the compact AppKit sidebar (record, screenshot, hide, quit) that Calendar reveals for an upcoming meeting and the tray hides after its recording stops (`docs/features/sidebar.md`). The menu bar icon keeps rumps' ordinary click behavior; no sidebar module reaches into rumps internals (`ui/macos.py` does, for notifications and app identity). `ui/screenshot_hotkey.py` calls Carbon through `ctypes` for the global screenshot shortcut. |

Cross-cutting modules live directly under `meeting_memory`: `__main__.py`,
`doctor.py`, and `logging_config.py`.

`types/capabilities.py` defines the stable capability IDs, five-state lifecycle,
and readiness report used by the local-first transition. The composition rules
and phase boundaries are canonical in
[`docs/local-first-contract.md`](docs/local-first-contract.md).
`types/artifacts.py`, `types/meeting.py`, and the local-first event objects define
the pure artifact, job-owner, post-commit policy, and worker-to-UI boundaries.

## Capability Composition

```text
Recording Core
├── Backup (required configuration; provider failure remains isolated)
├── Transcription (Local by default; explicitly disableable)
├── Calendar (optional)
└── Notes (optional; consumes a reviewed transcript)
```

Recording Core plus complete Backup configuration gate the normal recording
UI. Provider adapters are constructed, checked, and failed independently; live
B2 reachability is not a recording gate. All provider processing starts from a
durably committed local recording and must preserve it on failure. Recording
Core assembles `recording.m4a` and the schema-v2 metadata stub in app-owned
staging on the `MEETINGS_DIR` filesystem, then publishes the complete meeting
directory with one atomic rename.

`config/runtime.py` loads Recording Core independently and treats complete
legacy `.env` provider groups as credential inputs. Transcription provider
and external consent accept app/process sources only; an inherited AssemblyAI
key never activates cloud. `ui/runtime_app.py` is the
composition root: it routes missing/disabled Backup to the setup tray, builds
only configured adapters, starts Calendar only when configured, and captures
Transcription/Backup policy at local commit time.

The local-first runtime substrate is split by filesystem responsibility:
`service/atomic_io.py` owns fsync and macOS no-clobber rename primitives,
`pinned_fs.py` owns component-wise no-follow staging access, and
`meeting_document.py` pins an owned schema-v2 meeting directory for all state,
body, and revision operations. `meeting_locks.py` owns per-meeting
serialization, while `meeting_store.py` assembles and publishes complete local
directories. `stage_integrity.py` pins the private stage and accepted audio
before any path-based native validation, then revalidates their identities,
size, and digest immediately before rename and against the published final.
`meeting_state.py`, `transcript_state.py`, and `speaker_state.py`
own CAS transitions and whole-document Transcription/speaker transactions with
same-write Backup reconciliation. `file_snapshot.py` provides stable regular
file reads for local Notes input. `recovery_index.py`, `recovery_journal.py`,
`recovery_marker.py`, `legacy_recovery_index.py`, `recovery_audio.py`,
`recovery_commit.py`, and `recovery_cleanup.py` provide private indexed capture
sessions, explicit
once-only legacy discovery, and verified M4A materialization. The trusted
configured legacy root is canonicalized once so macOS temporary-directory
aliases remain compatible; candidates beneath it stay no-follow. Recovery
keeps the exact source pinned while MeetingStore publishes it. Direct M4A
recovery checks copied size and digest; WAV recovery gives an injected
converter a verified private snapshot path and removes that snapshot before
publication. Both paths require a caller-supplied, native-compatible M4A
validator that establishes a complete container with AAC audio. The service has
no signature-only fallback. The validator receives a read-only inherited file
descriptor for the exact pinned candidate; because AVFoundation cannot open
that descriptor path directly, the native helper copies it to a private 0600
temporary M4A inside a Python-owned 0700 directory and validates the entire
copy. Python removes that directory even if the helper times out. The store
still compares the pinned candidate's identity, size, and digest before and
after validation and after publication. A successful commit
issues a sealed cleanup capability binding both the published directory and
the final audio device/inode, size, and digest.
`backup_revision.py` and `backup_snapshot_fs.py` capture immutable revision
snapshots from one pinned meeting directory; their meeting slug comes from that
directory's owned transcript rather than a caller argument. Default snapshot
staging is beneath the pinned root's canonical path, including when the
configured meetings root is a lexical symlink; explicit snapshot roots retain
the component-wise no-follow boundary.
`repo/b2_snapshot.py` copies the verified pair through private writers, closes
those writers, reopens read-only views, and unlinks their names. Identity and
revision come from those exact anonymous bytes, and only the read-only streams
reach the per-object adapter. Path or provider mutation therefore
cannot change bytes between validation, upload, or retry. The adapter also honors
monotonic worker cancellation at provider boundaries. Pure revision framing
lives in `types/backup.py` so the service and repository cannot drift.

`service/local_commit.py` enforces atomic commit → verified recovery cleanup →
typed success event → optional worker order. Cleanup failure emits a typed
pending outcome and starts no provider work. `runtime_transcription.py`,
`runtime_jobs.py`, and
`runtime_retry.py` own provider-ID CAS, per-meeting single flight, immutable B2
snapshots, cancellation, and explicit ownership-aware retries. Schema-v2 work
never passes through the compatibility `Pipeline` or legacy whole-file writers.
`runtime_files.py` rejects caller metadata or paths that disagree with the
single pinned owned meeting before either optional provider runs. MeetingStore
seals the published directory device/inode in `MeetingFiles`; explicit retries
seal it from their pinned scan. Runtime then binds that identity into a handle
before thread start;
Transcription and Backup require that identity again inside every capture,
claim, provider-ID CAS, completion, failure, and retry write. Replacing the
path with an otherwise valid owned clone therefore cannot cause egress or
mutate the clone.
`legacy_snapshot.py` keeps compatibility retries isolated: provider bytes and
identity come from one private read-only snapshot, and the local legacy update
is allowed only if the pinned directory and metadata remain unchanged.
`runtime_legacy_recovery.py` owns the explicit, once-only legacy scan session;
normal startup never scans the old temp root.
`runtime_notes.py` snapshots a confirmed owned transcript, calls Notes outside
the meeting lock, then revalidates and atomically publishes through the pinned
directory. Legacy Notes compatibility uses the same private metadata snapshot
and compare-before-write boundary without routing legacy files through a v2
state writer.

`service/readiness.py` builds the complete typed `ReadinessReport` and owns
Recording Core checks. `service/readiness_integrations.py` evaluates provider
configuration groups independently and short-circuits Calendar before
any Keychain read when its local opt-in or credentials file is absent. The CLI
doctor and `ui/setup_readiness.py` consume that same report; doctor succeeds
only when Recording Core and Backup configuration are usable. Explicit in-app
checks run on a worker and return `ReadinessChecked` to the main thread; normal
startup performs no readiness, native-helper, or provider network probe.

Before publication, a private app-owned journal binds source provenance and
commit-time policy to an opaque token. MeetingStore puts that token inside the
hidden stage before the same atomic directory rename. Both app and legacy
retries can therefore locate and validate the exact visible directory/audio
without republishing, including after an uncertain parent fsync or cleanup
failure. The tray reports uncertainty/pending state and starts no provider;
verified cleanup and journal clearing precede `RecordingCommitted` and jobs.

## Local Transcription Boundary

`types/transcription.py` defines provider, versioned external consent, attempt,
and immutable audio identity. `config/transcription_resolution.py` resolves
Local by default, enabled unless explicitly disabled. The settings
`TRANSCRIPTION_PROVIDER` and `ASSEMBLYAI_CONSENT` are app/process-only; legacy
`.env` and imports cannot supply them. Local reads no cloud key. AssemblyAI
requires explicit selection, `external-audio-v1` acceptance, and a credential
before any outbound operation.

`repo/local_models.py` owns bounded platform/runtime/cache checks and explicit
preparation; `local_model_cache.py` validates pinned manifests, sizes, hashes,
and legitimate Hugging Face cache links. Native arm64 macOS on Apple Silicon
with Metal is required. Missing/corrupt weights leave work pending; unsupported
execution or inference failure preserves audio and provides an action. No
failure selects AssemblyAI. Startup and doctor neither download nor load
weights. `service/local_model_preparation.py` owns preparation state and typed
worker-to-main events; native controls show phases, cancellation, and recovery.
Preparation never schedules historical transcription.

`repo/local_process.py` serializes download/loading across app instances and
runs short-lived workers with an allowlisted environment, no inherited cloud
credentials, closed unrelated descriptors, and offline inference. The lock
covers teardown. `repo/local_transcription.py` consumes the validated audio
snapshot, uses `native_audio_decoding.py` to decode M4A through AVFoundation to
private mono 16 kHz PCM, validates output, and cleans temporary files. It needs
no system FFmpeg. Each inference loads Whisper then Nemotron sequentially and
exits the child to release Metal allocations. Content stays out of arguments
and worker logs. This does not claim complete OS sandboxing.

Whisper uses pinned `mlx-community/whisper-large-v3-turbo-asr-fp16`, word
timestamps, `condition_on_previous_text=False`, automatic language detection,
and `task="transcribe"`; Nemotron uses pinned
`mlx-community/Nemotron-3-Diarization`. The exact revisions are in
[the transcription feature](docs/features/transcription.md#models-and-language)
and the repository manifest. `service/local_transcription.py` aligns words by
maximum positive overlap, retains Unknown for gaps, and preserves text without
word timing. Complete diarization failure publishes no partial transcript or
review/Notes event.

`service/transcription_attempts.py` claims provider/attempt/running state
atomically before execution. Completion and retry compare that identity and
the captured audio/directory identities. Remote IDs remain optional,
cloud-specific compatibility fields and cannot authorize Local polling or
uploads. Existing whole-document CAS and Backup reconciliation remain intact.
Provider saves pause new jobs until restart; successful transcriptions remain
terminal. Explicit pending/failed retry is separate from model preparation.

Local recognition does not remove other data flows: B2 receives
recording/transcript snapshots, enabled Anthropic review preparation receives
bounded transcript context before confirmation, and enabled Notes receives the
confirmed excerpt. Model preparation contacts Hugging Face without meeting
content. See the local-first contract for consent and triggers.

## Native Audio Boundary

`repo/native/` contains a small Swift helper compiled during setup and copied
inside `Meeting Memory.app`. Python starts it as a subprocess and receives
newline-delimited lifecycle events through `repo/native_audio.py`.

- **Full Meeting** uses ScreenCaptureKit to capture system audio and the current
  default microphone without changing macOS input or output routing.
- **Silent System Only** uses a Core Audio process tap with muted playback. It
  captures system audio, excludes the microphone, and leaves the selected audio
  devices unchanged.
- The helper aligns and mixes captured streams into an incremental 16 kHz mono
  WAV. System and microphone presentation timestamps are rebased against
  independent first-sample anchors plus a shared monotonic arrival clock, so a
  difference between ScreenCaptureKit clock domains cannot trim an entire
  source.
- The helper emits source-health snapshots every five seconds and a mandatory
  final snapshot. `repo/native_audio_health.py` detects missing, stalled,
  persistently silent, or materially discarded source audio. Discard health
  distinguishes a contiguous loss from harmless distributed resampling trims,
  and recovered conditions clear the tray warning. The mixer reports consecutive
  system-audio silence separately from its lifetime peak, so a past signal
  cannot hide an ongoing silence. Final active warnings and
  bounded warning history are retained separately in the recovery index,
  `transcript.md`, and `app.log`.
- The same helper first converts the completed WAV to M4A through
  AVFoundation. If that host does not expose an AAC encoder, the helper invokes
  its exact bundled sibling `MeetingMemoryFFmpegAudioEncoder`: a thin, static,
  source-pinned LGPL FFmpeg build with networking, autodetection, shared
  libraries, and unrelated codecs/containers disabled. Its arguments are a
  fixed PCM-WAV-to-16-kHz-mono-AAC/M4A allowlist; no caller-provided option is
  forwarded.

This boundary intentionally avoids virtual audio drivers, Aggregate Devices,
`sounddevice`, and arbitrary system or Homebrew FFmpeg installations. The
fallback encoder is built reproducibly for the app architecture, shipped as a
separate executable with its LGPL license, source offer, and exact verified
source archive, and verified as a bundle resource.

## Boundary Rules

- Modules may import from their own layer or a lower layer only.
- External SDK imports are contained to `repo/`.
- `rumps` imports are contained to `ui/`. Sidebar layout/panel modules take an
  injected AppKit namespace (`ui/sidebar_appkit.py`) rather than importing
  AppKit.
- Background workers communicate with the UI through `types/events.py` objects
  and a thread-safe queue.
- Python and Swift source files stay at or below 300 lines.

These rules are enforced by `tests/test_structure.py`.

## Threading Model

- Main thread: tray UI and notifications.
- Calendar watcher: daemon poll loop.
- Native audio helper: ScreenCaptureKit/Core Audio capture callbacks and WAV
  writing in a separate process.
- Local commit: one background worker per stopped recording or explicit recovery.
- Optional jobs: independent per-meeting Transcription and Backup workers.

The recording transition ends after the new local recovery source has closed
and its commit worker has been launched. It does not join conversion or any
optional job, so a new capture can start while the previous meeting is still
being published or transcribed.

Background threads must not call UI APIs directly. They emit events, and the UI
drains those events on the main thread.

The local-commit worker emits `RecordingCommitted`
after atomic publication and optional transcription emits `TranscriptReady`
only after job success or `TranscriptionFailed` on failure. The tray main thread
alone translates those typed events into silent recording-save updates and
actionable Transcript ready and Transcription failed notifications.

Runtime startup follows the same boundary and isolates optional adapter
construction failures from Recording Core. Capability-aware setup/doctor is
active.

## Progressive Configuration Composition

Phase 4A provides the storage and pure-resolution foundation.
`types/configuration.py` and
`types/configuration_resolution.py` define the allowlisted non-secret document,
opaque versioned `SecretRef`, typed provider secret bundles, enablement, and
value-free provenance. `config/schema.py` and `config/resolution.py` implement a
pure resolver with the future precedence `process env > app preference/active
Keychain ref > legacy .env > default`. An explicit optional disable masks app
and legacy values; only a complete valid process-environment group overrides
it. An unavailable/corrupt app document fails optional capability selection
closed while Recording Core remains resolvable.

`service/preference_store.py` and `preference_store_fs.py` store only allowlisted
non-secrets, enablement, and opaque references in a private atomic JSON file
under Application Support. Component-wise no-follow directory pinning, strict
0700/0600 ownership/modes, a writer lock, and revision compare-and-swap prevent
unsafe paths and lost concurrent updates. Unconditional `save` is create-only
bootstrap; every later Phase 4 writer must load a snapshot and use
compare-and-swap.
This includes the structured `KNOWN_SPEAKERS` value. The editable, versioned
Notes profile and its general guidance are a separate private file at
`~/Library/Application Support/meeting-memory/prompts/summary.md`; the
repository prompt is only the versioned built-in fallback and is never the
destination of an app-managed edit. The profile declares ordered section IDs,
titles, audience, Markdown format, section guidance, metadata choices, and
non-secret reusable fields. For Notes generation, Anthropic receives the general guidance, exact
section contract, and speaker-confirmed transcript; it never receives the
local report wrapper or private storage markers.
`repo/secret_store.py` writes provider payloads under immutable generated
Keychain accounts in a service distinct from the compatible Google OAuth token
service. Multi-field B2 credentials form one payload, so a single preference
replace activates the matching secret and destination settings together.

Phase 4B activates those read boundaries through
`service/configuration_loader.py`. Its typed fixed scopes prevent a narrow
consumer from reading unrelated secrets: runtime and readiness resolve all
capabilities, auth resolves only Calendar's local settings, search resolves
only `MEETINGS_DIR`, and summarize resolves `MEETINGS_DIR` plus Notes. Each
call snapshots process environment, legacy `.env`, and app preferences once;
only exact app-enabled generic Keychain references in that scope are read,
under one bounded deadline. Materialization explicitly supplies every runtime
field and disables Pydantic's ambient sources, so provenance and effective
values cannot diverge. Provider construction and network access remain outside
the loader.

Normal runtime startup still performs no readiness, native-helper, provider,
or Google OAuth-token probe. It may read only the exact active generic
Keychain references required by configured runtime capabilities.

Phase 4C adds an explicit, non-destructive migration engine.
`types/configuration_migration.py` is the value-free preview, confirmation, and
outcome boundary. `service/configuration_migration_source.py` performs strict,
stable, bounded reads; `configuration_migration_plan.py` owns tri-state merge
rules; `configuration_migration_cas.py` classifies exact post-CAS visibility;
`configuration_migration_state.py` holds the private storage boundary;
and `configuration_migration.py` owns the single-use binding lifecycle and
secret-write-before-preference-CAS ordering. The binding retains only source
identity/digest, the exact preference snapshot, and safe selectable capability
IDs. It never retains parsed source values. Apply reparses the unchanged source,
rechecks it after immutable secret writes, and performs one preference CAS.
Failures delete only refs created by that attempt. Visible-but-not-durable and
ambiguous CAS outcomes retain refs so preferences never point to deleted
secrets; ambiguous activation is not reported as activated and must be checked
before retry. A cleanup failure can leave only an unreachable immutable
generation and is surfaced for attention. `.env` is never
written or deleted, process values are presence-only and never imported, and
the compatible Google OAuth identity is untouched.

Runtime, readiness, search, summarize, doctor, and startup never invoke the
migration engine automatically. Phase 4D's worker coordinator is its only
active consumer and requires an explicit native preview, whole-capability
selection, and second confirmation. The same coordinator binds forms to an
exact preference snapshot, verifies only the capability's exact secret ref,
and activates immutable replacements through one CAS. It invokes monotonic
runtime pause controls before emitting any possibly activated terminal event.
Typed operation IDs keep AppKit on the main thread and storage, OAuth,
migration, and prompt I/O on workers. Both tray modes share the native surface;
no reachable UI action imports the legacy `.env` writers.

## Captured Runtime Layout

`types/runtime_layout.py` defines the pure checkout/bundled filesystem contract,
and `config/runtime_layout.py` captures it once per process. Active configuration,
migration, readiness, OAuth/prompt reads, native-helper lookup, and pinned local
I/O no longer consult the ambient working directory. Checkout-relative process
paths use the captured project root; selected legacy paths use the selected
`.env` parent; app-owned relative paths and the default editable Notes
profile document use Application Support. Anthropic receives only the general
guidance, generated section recipe, fixed output contract, and confirmed
transcript; the validated Markdown wrapper and encoded profile remain local.
The native Notes Customization workspace parses the combined private file at
the UI boundary: Templates offers Classic and Personal Focus, while Advanced
edits a typed one-to-eight-section model with a live preview. App-owned storage
markers never appear in the editor. Bundled mode
does not scan for `.env`, rejects relative process paths, uses the exact bundled
Swift helper, and requires an explicit file selection before legacy preview.
Migration converts selected legacy path values to absolute app preferences before
the final CAS while leaving the source file byte-identical.
For upgrade compatibility, the exact former scaffold value
`SUMMARY_PROMPT_FILE=prompts/summary.md` resolves through the current default
path instead of pinning personal edits to the checkout. Other legacy and
process path overrides keep their normal provenance rules.

The standalone artifact is a PyInstaller `onedir + windowed` bundle built once
per native architecture. A frozen, value-free self-check imports collected SDK
and AppKit boundaries and verifies immutable resources without Keychain, network,
provider, or preference access. The repository verifier rejects architecture
drift, external Mach-O linkage, build-machine paths, private configuration files,
external symlinks, forbidden hardened-runtime exceptions, and smoke-test writes.
The only public-release workflow is manual and bound to a protected GitHub
Environment. It verifies every nested signature and Team ID, inspects the
accepted Apple notarization log, staples and re-verifies each thin app, and
publishes ZIPs plus SHA-256 files only after both architectures pass. The
workflow definition does not imply that owner credentials or approval exist.

## Speaker Suggestion Review

`repo/claude_speaker_identification.py` uses the existing Anthropic key with
fixed `claude-haiku-5-5` and low effort. It reuses the Notes JSON-object
normalizer to accept fenced JSON, then validates the exact proposal schema.
Typed request, response-format, and truncated-output failures expose sanitized
manual-fallback messages; logs contain counts and error categories plus local speaker-proposal diagnostics
(meeting folder name, proposed labels/names, bounded evidence quotes, and validation
acceptance). Diagnostics JSON-escape text and exclude raw provider payloads. `service/speaker_excerpt.py` extracts bounded
whole utterances without frontmatter. `service/speaker_suggestions.py` gates
requests on available named candidates, resolves exact local roster aliases,
validates exact same-speaker evidence, and caches
successful proposals only for the session. The roster reuses private
`KNOWN_SPEAKERS` preferences with descriptions; matching aliases/emails stay
local.

Named attendees without profiles use empty descriptions. Unresolved email-only
or ambiguous candidates stay local and disable elimination without blocking
direct proposals. The typed proposal method distinguishes direct matches from
elimination. Validation accepts at most one elimination after direct matches
leave one candidate and one substantive label; Unknown is excluded and never
assigned by elimination. The native review marks the method beside the quote
and includes resolved canonical names in its selectable options without
changing the stored candidates or review identity.

The tray intercepts `TranscriptReady` and starts `SpeakerReviewFlow.prepare`
on a worker. Typed `SpeakerReviewReady` returns to the main thread, which
re-reads local identity and saves the assignments when at most one substantive
speaker needs a name. The last name comes from the unique unused resolved
candidate when available. Otherwise the diarized label stays. With two or more
unnamed speakers, the tray caches the prepared review and offers Review
Speakers. A click uses that cache or joins an existing worker. Historical Debugging review
prepares on demand. Changed transcript identity triggers worker reload before
display. Canceling and reopening the same review makes no new provider request.
Notes pause applies to both requests and cached proposals.

Automatic assignment and manual review share the local confirmation path. Runtime
Notes send the reviewed body without a Calendar prefix. A fixed identity
contract in `config/defaults.py` prevents the configured Notes model from
reinferring anonymous identities; explicitly named task recipients remain
allowed. The former automatic Notes mode and its UI preference are retired.

## Known Speakers Onboarding

`service/speaker_history.py` reads bounded, owned confirmed transcript records
through no-follow descriptors. It takes exact alias names and only their own
utterances; kept labels and unconfirmed records supply no identities. The latest
200 folders supply at most 20 named meetings. Per-person excerpt allocation
prevents earlier speakers from consuming the entire 60,000-character budget.
`types/speaker_knowledge.py` carries local drafts, person excerpts, topic proposals,
and sanitized UI events. `repo/claude_speaker_topics.py` performs only the explicit
Haiku request; the service checks unique names, description bounds, and exact
same-person quote evidence before presenting editable topics.

`service/speaker_knowledge.py` binds each draft to an atomic preference snapshot.
Ordinary editing uses the stored roster, including an explicitly empty list;
importing confirmed history is a separate action. Save replaces only
`KNOWN_SPEAKERS` using the existing preference-store CAS and preserves all other
settings and credential references. A competing Calendar or configuration save
produces a conflict. Runtime composition remains immutable until restart, while
an already-started Notes job is unaffected by a roster save.

`ui/speaker_knowledge.py` owns native main-thread forms and launches local I/O and
optional topic work on workers. The runtime and setup menus expose the same entry;
setup composes a local names-only service on explicit use. Startup offers only
when an empty roster has confirmed names; post-review offers follow the Notes
start attempt. `speaker-onboarding.json`, stored privately beside app preferences,
atomically records offer suppression using hashes of exact names. Offer-only
failures are sanitized and do not alter an open edit or show startup modals.
The native roster form scrolls without dropping entries and starts at the first
row. `service/runtime_retry_sweeps.py` contains the existing explicit runtime
retry composition, extracted to keep the entrypoint within the source size limit.
