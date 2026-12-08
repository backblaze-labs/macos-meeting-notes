"""Automatic assignment for newly transcribed meetings."""

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from test_speaker_review_ui import FakeRumps, _state

from meeting_memory.types.events import SpeakerReviewReady
from meeting_memory.ui.speaker_review_flow import SpeakerReviewFlow


@pytest.mark.parametrize(
    "labels,suggestions,remaining_candidates,expected",
    [
        (
            ("Speaker A", "Speaker B", "Unknown"),
            {"Speaker A": "Alex", "Speaker B": "Casey"},
            (),
            {"Speaker A": "Alex", "Speaker B": "Casey"},
        ),
        (
            ("Speaker A", "Speaker B"),
            {"Speaker A": "Alex"},
            ("Alex", "Casey"),
            {"Speaker A": "Alex", "Speaker B": "Casey"},
        ),
        (
            ("Speaker A", "Speaker B"),
            {"Speaker A": "Alex"},
            ("Alex", "Casey", "Drew"),
            {"Speaker A": "Alex", "Speaker B": "Speaker B"},
        ),
        (
            ("Speaker A", "Speaker B", "Speaker C"),
            {"Speaker A": "Alex"},
            ("Alex", "Casey", "Drew"),
            None,
        ),
        (("Speaker A",), {}, (), {}),
    ],
    ids=("all-named", "by-elimination", "ambiguous", "two-unassigned", "one-anonymous"),
)
def test_new_transcript_only_offers_review_for_multiple_unassigned(
    monkeypatch, tmp_path, labels, suggestions, remaining_candidates, expected
):
    state = replace(
        _state(tmp_path),
        speaker_labels=labels,
        speaker_suggestions=suggestions,
        elimination_candidates=remaining_candidates,
    )
    monkeypatch.setattr(
        "meeting_memory.ui.speaker_review_flow.load_speaker_review", lambda _p: state
    )
    presented = Mock()
    monkeypatch.setattr(
        "meeting_memory.ui.speaker_review_flow.open_speaker_review_window", presented
    )
    controller = SimpleNamespace(
        event_queue=Mock(),
        confirm_speaker_aliases=Mock(),
        keep_speaker_labels=Mock(),
        generate_notes=Mock(),
        notes_available=True,
    )
    after_review = Mock()
    flow = SpeakerReviewFlow(controller, FakeRumps(), Mock(), after_review=after_review)
    assert flow.handle_event(SpeakerReviewReady(state, tmp_path, "Standup"))

    presented.assert_not_called()
    if expected is None:
        controller.confirm_speaker_aliases.assert_not_called()
        controller.keep_speaker_labels.assert_not_called()
        controller.generate_notes.assert_not_called()
        after_review.assert_not_called()
        assert controller.event_queue.put.call_args.args[0].action == "review_speakers"
    else:
        if expected:
            controller.confirm_speaker_aliases.assert_called_once_with(tmp_path, expected)
            controller.keep_speaker_labels.assert_not_called()
        else:
            controller.keep_speaker_labels.assert_called_once_with(tmp_path)
            controller.confirm_speaker_aliases.assert_not_called()
        controller.generate_notes.assert_called_once_with(tmp_path)
        after_review.assert_called_once_with(tmp_path)
        assert all(
            call.args[0].action != "review_speakers"
            for call in controller.event_queue.put.call_args_list
        )
