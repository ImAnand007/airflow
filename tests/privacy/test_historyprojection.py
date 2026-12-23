from __future__ import annotations

from dataclasses import replace

import pytest

from runtime import historyprivacy, longtask, puthere
from runtime.goingon import BROKE_OFF
from runtime.mishaps import REPLY_CUT
from runtime.progress.effectmark import NO_EFFECT_MARK
from runtime.progress.tracker import NO_EFFECT
from runtime.snapshot import Element


@pytest.mark.parametrize("controls", [True, False])
def test_new_results_and_wait_replacements_match_a_fresh_projection(controls: bool) -> None:
    entries = ['type #3 "private words"', NO_EFFECT, "unknown line"]
    projection = historyprivacy.PlannerHistory(entries, controls=controls)
    for turn in range(300):
        if turn % 10 in {1, 2}:
            longtask.waited(entries, turn)
        else:
            entries.extend([f'open_path "file-{turn}"', NO_EFFECT, "press #1   -> error: hidden"])

        expected = historyprivacy.planner_history(entries, controls=controls)
        visible = projection.view()
        assert visible == expected
        visible.append("modified by the caller")


def test_redacted_entries_do_not_share_state_between_sessions() -> None:
    original = ['type #3 "private words"', NO_EFFECT]
    first = historyprivacy.PlannerHistory(original, controls=True)
    second = historyprivacy.PlannerHistory(["press #2"], controls=True)
    assert first.view() == ["type #3", NO_EFFECT]
    assert second.view() == ["press #2"]
    assert first.view() == ["type #3", NO_EFFECT]


def test_only_the_exact_counter_hint_passes_in_public_controls_mode() -> None:
    hint = "The counter changed."
    projection = historyprivacy.PlannerHistory([hint, hint + " secret", hint + "\n10"], controls=True)

    assert projection.view() == [hint]


def test_a_marked_action_keeps_its_no_effect_mark_in_controls_mode() -> None:
    marked = "press #12" + NO_EFFECT_MARK

    projection = historyprivacy.PlannerHistory([marked], controls=True)

    assert projection.view() == [marked]


def test_the_corrective_line_passes_the_projection_in_controls_mode() -> None:
    entries = ["press #1", puthere.CORRECTIVE]
    projection = historyprivacy.PlannerHistory(entries, controls=True)

    assert projection.view() == ["press #1", puthere.CORRECTIVE]


@pytest.mark.parametrize("note", [BROKE_OFF, REPLY_CUT])
def test_a_planner_of_controls_is_told_that_this_mac_failed(note: str) -> None:
    projection = historyprivacy.PlannerHistory(["press #1", note], controls=True)

    assert projection.view() == ["press #1", note]


def test_a_control_is_named_in_the_history_unless_it_is_secure() -> None:
    button = Element(3, "AXButton", "button", "Send")

    assert historyprivacy.named("press #3", button) == 'press #3 (button "Send")'
    assert historyprivacy.named("press #3", replace(button, secure=True)) == "press #3"
    assert historyprivacy.named("press #3", None) == "press #3"
