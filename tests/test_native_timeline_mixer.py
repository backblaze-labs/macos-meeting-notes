"""Executable regression test for independent ScreenCaptureKit audio clocks."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import pytest

from meeting_memory.repo.native_audio_health import HelperStatus

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "src" / "meeting_memory" / "repo" / "native"
SOURCES = (NATIVE / "NativeCapture.swift", NATIVE / "TimelineMixer.swift")


@pytest.fixture(scope="module")
def timeline_recording(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[dict]]:
    if sys.platform != "darwin":
        pytest.skip("native mixer targets macOS")
    tmp_path = tmp_path_factory.mktemp("timeline")
    swiftc = shutil.which("swiftc")
    if swiftc is None:
        pytest.skip("Swift compiler is unavailable")
    harness = tmp_path / "TimelineHarness.swift"
    harness.write_text(
        """
        import Foundation

        @main
        struct TimelineHarness {
            static func main() throws {
                let output = URL(fileURLWithPath: CommandLine.arguments[1])
                let mixer = TimelineMixer(
                    writer: try WAVWriter(url: output),
                    enabledSources: [.system, .microphone]
                )
                try mixer.add(
                    Array(repeating: 0.2, count: 1600),
                    source: .system,
                    presentationSeconds: 1000,
                    arrivalSeconds: 10
                )
                try mixer.add(
                    Array(repeating: 0.4, count: 1600),
                    source: .microphone,
                    presentationSeconds: 0,
                    arrivalSeconds: 10.05
                )
                try mixer.finish()

                let metricsOutput = output.deletingPathExtension()
                    .appendingPathExtension("metrics.wav")
                let metricsMixer = TimelineMixer(
                    writer: try WAVWriter(url: metricsOutput),
                    enabledSources: [.system, .microphone]
                )
                try metricsMixer.add(
                    Array(repeating: 0.2, count: 1600),
                    source: .system,
                    presentationSeconds: 0,
                    arrivalSeconds: 10
                )
                try metricsMixer.add(
                    Array(repeating: 0.4, count: 1600),
                    source: .microphone,
                    presentationSeconds: 0,
                    arrivalSeconds: 10
                )
                try metricsMixer.add(
                    Array(repeating: 0.4, count: 1600),
                    source: .microphone,
                    presentationSeconds: 0.0999375,
                    arrivalSeconds: 10.1
                )
                let metrics = metricsMixer.metrics(startedAt: 10, now: 10.1)
                guard
                    let microphone = metrics["microphone"] as? [String: Any],
                    microphone["discarded_frames"] as? Int64 == 1,
                    microphone["largest_discarded_run"] as? Int64 == 1
                else {
                    throw CaptureError.message("rounding trim metrics are invalid")
                }
                try metricsMixer.finish()

                let silenceOutput = output.deletingPathExtension()
                    .appendingPathExtension("silence.wav")
                let silenceMixer = TimelineMixer(
                    writer: try WAVWriter(url: silenceOutput),
                    enabledSources: [.system, .microphone]
                )
                for (index, sample) in [(10.0, 0.2), (99, 0), (100, 0), (105, 0),
                                        (106, 0.02), (196, 0), (197, 0)].enumerated() {
                    let (now, systemLevel) = sample
                    let presentation = Double(index) / 10
                    try silenceMixer.add(
                        Array(repeating: Float(systemLevel), count: 1600),
                        source: .system,
                        presentationSeconds: presentation,
                        arrivalSeconds: now
                    )
                    try silenceMixer.add(
                        Array(repeating: 0.4, count: 1600),
                        source: .microphone,
                        presentationSeconds: presentation,
                        arrivalSeconds: now
                    )
                    let event: [String: Any] = [
                        "event": now == 197 ? "stopped" : "health",
                        "mode": "full-meeting",
                        "microphone": "Test Microphone",
                        "elapsed_seconds": now - 10,
                        "sources": silenceMixer.metrics(startedAt: 10, now: now),
                    ]
                    let data = try JSONSerialization.data(withJSONObject: event)
                    print(String(decoding: data, as: UTF8.self))
                }
                try silenceMixer.finish()
            }
        }
        """,
        encoding="utf-8",
    )
    executable = tmp_path / "timeline-harness"
    module_cache = tmp_path / "module-cache"
    module_cache.mkdir()
    command = [
        swiftc,
        "-module-cache-path",
        str(module_cache),
    ]
    for framework in (
        "AVFoundation",
        "CoreAudio",
        "CoreMedia",
        "ScreenCaptureKit",
    ):
        command.extend(["-framework", framework])
    command.extend([*(str(source) for source in SOURCES), str(harness), "-o", str(executable)])
    compilation = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert compilation.returncode == 0, compilation.stderr

    output = tmp_path / "mixed.wav"
    result = subprocess.run(
        [str(executable), str(output)], check=True, timeout=10, capture_output=True, text=True
    )
    return output, [json.loads(line) for line in result.stdout.splitlines()]


def test_timeline_mixer_rebases_each_source_clock_without_dropping_it(
    timeline_recording: tuple[Path, list[dict]],
) -> None:
    output, _ = timeline_recording
    with wave.open(str(output), "rb") as audio:
        assert audio.getnframes() == 2_400


def test_system_audio_warns_again_after_recovering_from_silence(
    timeline_recording: tuple[Path, list[dict]],
) -> None:
    _, events = timeline_recording
    status = HelperStatus()
    initial, brief, silent, still_silent, recovered, silent_again, final = events

    status.observe(initial)
    assert status.active_warning() is None
    status.observe(brief)
    assert status.next_warning() is None

    status.observe(silent)
    warning = status.next_warning()
    assert warning is not None
    assert warning.code == "system_silent"
    assert status.active_warning() == warning

    status.observe(still_silent)
    assert status.next_warning() is None

    status.observe(recovered)
    assert status.active_warning() is None

    status.observe(silent_again)
    assert status.next_warning() == warning
    status.observe(final)
    assert status.next_warning() is None
    diagnostics = status.final_diagnostics()
    assert diagnostics is not None
    assert diagnostics.warnings == ("system_silent",)
    assert diagnostics.warning_history == ("system_silent",)
    system = diagnostics.to_payload()["sources"]["system"]
    assert system["peak"] == 0.2
    assert system["silence_seconds"] == 91
