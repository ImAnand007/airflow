from __future__ import annotations

import pytest

from runtime import historyprivacy, longtask, puthere
from runtime.progress.effectmark import NO_EFFECT_MARK
from runtime.progress.tracker import NO_EFFECT


@pytest.mark.parametrize("controls", [True, False])
def test_new_results_and_wait_replacements_match_a_fresh_projection(controls: bool) -> None:
    entries = ['type #3 "private words"', NO_EFFECT, "unknown line"]
    projection = historyprivacy.PlannerHistory(entries, controls=controls)
    boundary = 0
    for turn in range(300):
        private = turn in {40, 41, 170}
        if turn % 10 in {1, 2}:
            longtask.waited(entries, turn)
        else:
            entries.extend([f'open_path "file-{turn}"', NO_EFFECT, "press #1   -> error: hidden"])

        expected = historyprivacy.planner_history(entries, controls=controls, private=private, hidden_before=boundary)
        visible = projection.view(private=private, hidden_before=boundary)
        assert visible == expected
        visible.append("modified by the caller")
        if private:
            entries.append('key cmd+l')
            boundary = len(entries)


def test_a_private_turn_wipes_previous_actions_even_when_the_next_turn_omits_the_boundary() -> None:
    entries = ['open_app "Private"', NO_EFFECT, 'type #3 "private words"']
    projection = historyprivacy.PlannerHistory(entries, controls=False)
    assert projection.view() == entries
    assert projection.view(private=True) == [NO_EFFECT]
    entries.append("press #4")
    assert projection.view() == [NO_EFFECT, "press #4"]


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
    assert projection.view(private=True) == []
    assert projection.view() == []


def test_a_marked_action_keeps_its_no_effect_mark_in_controls_mode() -> None:
    marked = "press #12" + NO_EFFECT_MARK

    projection = historyprivacy.PlannerHistory([marked], controls=True)

    assert projection.view() == [marked]


def test_the_corrective_line_passes_the_projection_on_a_private_turn() -> None:
    entries = ["press #1", puthere.CORRECTIVE]
    projection = historyprivacy.PlannerHistory(entries, controls=True)

    assert projection.view(private=True) == [puthere.CORRECTIVE]
