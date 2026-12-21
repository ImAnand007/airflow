from __future__ import annotations

from runtime.progress.goals import parse_goal
from runtime.progress.tracker import Progress
from runtime.replanwait import RoundState
from runtime.session_types import Report
from runtime.snapshot import Snapshot
from runtime.taskends import KEEP_ACTING, Ending, TaskEnds, idle_rounds_limit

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
