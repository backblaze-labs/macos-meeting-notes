# Product

## Register

product

## Users

Knowledge workers on macOS who attend several video meetings each week and
want a private, searchable record without managing a server. They use the menu
bar app while moving between meetings and expect recording, transcription,
speaker review, and note generation to require little attention.

A first-time user is not assumed to have a Terminal workflow. Backup is optional and does not require an account to complete onboarding;
Transcription defaults to Local, enabled unless explicitly disabled, and
requires prepared models on native Apple Silicon with Metal. Calendar and
Notes remain progressive enhancements. Recording remains available when local
models are missing or incompatible.

## Product Purpose

Meeting Memory records meetings, creates diarized transcripts, derives useful
notes, keeps the canonical artifacts on the user's Mac, and backs them up to
optional Backblaze B2 storage. Success means the user can capture a
meeting reliably, understand what is happening at a glance, and later find
portable Markdown notes without having to reconstruct context.

The first success requires no B2 setup: launch the app, record about
30 seconds of real audio, stop, play the local result, and reveal it in Finder. Recording Core preserves the local artifact independently;
Transcription, Calendar, and Notes are optional capabilities.
Their composition and readiness semantics are defined in
[`docs/local-first-contract.md`](docs/local-first-contract.md).

## Brand Personality

Discreet, dependable, and practical. The app should feel calm during meetings,
plainspoken when it needs attention, and trustworthy around private data.

## Anti-references

Do not make the app feel like a marketing site, a decorative AI dashboard, or
an attention-seeking recording tool. Avoid novel controls where a standard
macOS affordance exists, hidden state, promotional copy, and visual decoration
that competes with the user's meeting.

## Design Principles

- Keep the meeting, not the app, at the center of attention.
- Make recording and processing state unmistakable at a glance.
- Prefer familiar macOS controls and language over custom interaction patterns.
  The one deliberate exception is the floating sidebar panel
  (`docs/features/sidebar.md`): a draggable, edge-snapping panel is not a
  stock menu-bar idiom. It is a companion, not the entry point: the menu bar
  icon opens a normal menu with Start Recording, and Calendar reveals the
  panel for an upcoming meeting while the status-bar timer keeps recording
  state visible after the panel hides.
- Require user-confirmed speaker identities before Notes. Prepare Claude Haiku
  suggestions for named Calendar attendees, using optional saved profiles, before
  offering Review Speakers. An unknown attendee does not block other suggestions.
  A unique remaining match may be proposed by elimination with an explicit review
  clue; unresolved or ambiguous assignments remain manual. Opening prepared
  review reuses its result, and Notes preserve the reviewed identities.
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

- Make the local people base discoverable through Configuration and a one-time
  offer from confirmed history or newly confirmed names. Draft names locally,
  keep unknown matches editable, and ask explicitly before suggesting topics
  from historical quotes. Saving the draft never changes Calendar setup.
- Present each consecutive displayed speaker turn on one transcript line, keeping
  its first timestamp and all spoken text in order. Start a new line when the
  speaker changes, including after an interruption. Apply the same formatting
  after speaker confirmation and relabeling, without re-transcribing audio.
- Preserve user control over private data, speaker identity, and AI behavior.
- Explain failures with a concrete recovery action.
- Let provider failures, including B2 upload failures after setup, preserve and
  expose the local recording with a concrete retry path.
- Support an optional private local ASR profile for English, Spanish or automatic
  language selection by meeting title, an optional Spanish-speaking attendee group,
  and a bounded technical vocabulary. A configured group selects Spanish only
  for a nonempty attendee list wholly within that group; an outsider selects
  English, overriding title rules. Missing attendees retain title/default policy. Keep
  the generic default automatic and preserve completed transcripts until explicit retry.
- Use Local recognition and diarization by default without a cloud credential.
  Keep model preparation explicit and separate from retrying existing work.
  Show actionable pending states without blocking recording.
- Name data egress before enabling an external integration. AssemblyAI requires
  provider selection and versioned external-audio consent. Existing keys and
  local failures never activate it. Saving a provider pauses new jobs until
  restart.
- Explain each data boundary: weights download from Hugging Face without
  meeting content; optional B2 Backup sends audio and transcripts; enabled
  Notes can send transcript context to Anthropic for suggestions before review
  and for Notes after confirmation. Local transcription is not a promise that
  the whole app runs offline or keeps all content on the Mac.

## Accessibility & Inclusion

Use native macOS controls and system typography so keyboard navigation, focus,
VoiceOver semantics, contrast, and text scaling follow platform conventions.
Never rely on color alone to communicate state. Keep motion minimal and honor
the system's reduced-motion preference wherever custom motion is introduced.

Notifications are reserved for failures and requests for user input, such as
speaker review or recording reminders. System audio that goes silent for 90
seconds during a recording triggers an alert, including after earlier capture
or after recovery from a previous silence warning. Successful recording saves, screenshots,
audio mode changes, and Notes generation update the app silently. The explicit
Test Notification action remains available for checking delivery.
Calendar polling alerts require three consecutive failed polls. Each outage
produces at most one alert, with at least 30 minutes between alerts per app
session even after recovery. DNS and connection failures show network recovery
hints; polling retries automatically and recovery is silent.


### Cancel an active recording

The menu bar menu offers **Cancel Recording…** while recording. The confirmation
defaults to **Keep Recording**. Choosing **Discard Recording** stops that capture
and deletes its temporary audio and recovery index, without saving a meeting,
transcribing, generating Notes, or backing it up. The confirmation applies only
to the session that was active when it opened. Stop Recording still saves normally.
