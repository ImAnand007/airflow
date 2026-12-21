from __future__ import annotations

import pytest

from runtime.replanwait import RoundState
from runtime.result import DONE, FAILED
from runtime.session_types import Report
from runtime.taskends import Ending, TaskEnds


def _told(lines: list[str], *, last_status: str = DONE, is_cloud: bool = True) -> list[str]:
    report, history = Report(lang="en", transcript="prepare the trip"), []
    report.actions = [{"line": line, "status": DONE} for line in lines]
    report.actions[-1]["status"] = last_status
    TaskEnds().round_ended(Ending(report, history, RoundState(), is_cloud, True, True))

    return [entry for entry in history if "only went between apps" in entry]


@pytest.mark.parametrize(("lines", "is_told"), [
    (["press #1", 'open_app "One"', 'open_app "Two"', 'open_app "One"'], True),
    (['open_app "One"', 'open_app "Two"', 'open_app "Three"'], False),
    (['open_app "One"', 'open_app "Two"'], False),
    (['open_app "One"', 'open_app "Two"', "key cmd+n", 'open_app "One"'], False),
], ids=["back and forth", "three different apps", "one round trip", "a step in between"])
def test_a_planner_that_only_goes_back_to_look_is_told_what_is_left(lines: list[str], is_told: bool) -> None:
    assert bool(_told(lines)) is is_told


def test_only_a_cloud_planner_that_ran_the_lines_is_told() -> None:
    lines = ['open_app "One"', 'open_app "Two"', 'open_app "One"']

    assert not _told(lines, is_cloud=False)
    assert not _told(lines, last_status=FAILED)
