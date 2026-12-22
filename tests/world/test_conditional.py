from __future__ import annotations

import pytest

from runtime.world import store

from .desk import LEARNING, NAMING, ask
from .test_session import world_file as world_file


@pytest.mark.parametrize("request_text", [
    "if Ana agrees make a folder called Taxes in Notes", "make a folder called Taxes in Notes when the meeting ends",
])
def test_a_request_with_a_condition_is_never_carried_out_before_the_planner_reads_the_screen(request_text: str) -> None:
    ask(request_text, [*LEARNING, NAMING])

    report, desk, planner = ask(request_text, ['answer "Not yet."\ndone'])

    assert desk.rows == [] and planner.requests


def test_the_known_first_part_of_a_request_with_a_condition_is_not_carried_out_first() -> None:
    ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])

    _, desk, _ = ask("make a folder called Trips in Notes and show the sidebar as soon as the meeting ends", ["done"])

    assert desk.rows == []


def test_a_task_that_waited_for_something_teaches_nothing() -> None:
    first, *rest = LEARNING

    report, desk, _ = ask("make a folder called Taxes in Notes once the notes are there",
                          [first, 'wait "the notes are there"', *rest, NAMING])

    assert desk.rows == ["Taxes"] and store.load().skills == {}
