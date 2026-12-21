from __future__ import annotations

import pytest

from runtime.longtask import AutomaticTurns
from runtime.progress.goals import parse_goal
from runtime.progress.tracker import UNVERIFIED, Progress
from runtime.replanwait import RoundState
from runtime.session_types import Report
from runtime.snapshot import Snapshot
from runtime.taskends import KEEP_ACTING, Ending, TaskEnds, idle_rounds_limit
from tests.support.progress_fakes import Replay

REQUEST = "keep playing until there is a 256 tile"


def _ends_after_idle_rounds(count: int, *, is_cloud: bool = True) -> list[str]:
    history: list[str] = []
    ends = TaskEnds()
    for _ in range(count):
        ends.round_ended(Ending(Report(lang="en", transcript=REQUEST), history, RoundState(), is_cloud, True, False))

    return history


def test_a_goal_the_screen_does_not_show_is_never_declared_done() -> None:
    report, history = Report(lang="en", transcript=REQUEST), []
    progress = Progress(report, history, parse_goal(REQUEST, "en"))
    progress.observe(Snapshot(app={"pid": 7}, texts=["64", "2"]))

    answers = [progress.request_finish() for _ in range(3)]

    assert answers == [True, True, True]
    assert not report.error and not report.finished
    assert '"256"' in history[-1]


def test_a_planner_is_told_to_act_before_its_last_round_without_an_action() -> None:
    limit = idle_rounds_limit()

    assert KEEP_ACTING.format(n=limit - 1) in _ends_after_idle_rounds(limit - 1)
    assert not any("No action ran" in line for line in _ends_after_idle_rounds(limit - 2))
    assert not any("No action ran" in line for line in _ends_after_idle_rounds(limit - 1, is_cloud=False))


@pytest.mark.parametrize("line", ['note "ready"', "draw circle #1", 'copy "ready"'])
def test_a_planner_that_declares_a_missing_goal_done_after_harmless_lines_is_stopped(line: str) -> None:
    session = Replay([["64"], ["128"]], ["key left", *[f"{line}\ndone"] * 40])

    report = session.handle(REQUEST, "en", max_rounds=AutomaticTurns(12))

    assert report.error == UNVERIFIED
    assert len(session.brain.histories) <= 6


def test_each_new_step_lets_the_planner_be_told_again_that_the_goal_is_missing() -> None:
    session = Replay([[str(number)] for number in range(3, 11)] + [["256"]], ["key left\ndone"] * 9)

    assert session.handle(REQUEST, "en", max_rounds=AutomaticTurns(12)).finished


def test_a_planner_told_only_the_controls_still_hears_that_the_goal_is_missing() -> None:
    session = Replay([["64"]], [])
    session.brain.sees_content = False

    session.handle(REQUEST, "en")

    assert "effect is unverified" in session.brain.histories[1][-1]
    assert KEEP_ACTING.format(n=2) in session.brain.histories[2]
    assert "256" not in str(session.brain.histories)
