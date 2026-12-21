from __future__ import annotations

from runtime.judging.completion import NOT_DONE
from tests.planning.test_judging_completion import Judge, JudgedBoard
from tests.planning.test_longtask import Planner


def test_a_judge_that_is_sure_the_task_is_not_done_sends_the_done_back_once() -> None:
    planner = Planner(["done", "done"])
    judge = Judge({"task_done": 0.1})
    session = JudgedBoard(planner, judge, rounds=4)

    report = session.handle("play a game", "en")

    assert report.finished
    assert [name for name, _ in judge.asked] == ["task_done"]
    assert report.judge_objections == 1 and report.judge_overruled == 1
    assert any(NOT_DONE in line for line in planner.turns[1]["history"])


def test_a_judge_that_is_not_confident_never_objects() -> None:
    planner = Planner(["done"])
    judge = Judge({"task_done": 0.5})
    session = JudgedBoard(planner, judge, rounds=3)

    report = session.handle("play a game", "en")

    assert report.finished and len(planner.turns) == 1
    assert [name for name, _ in judge.asked] == ["task_done"]
    assert report.judge_objections == 0 and report.judge_overruled == 0


def test_a_new_action_between_two_dones_allows_a_second_objection() -> None:
    planner = Planner(["done", "press #1\ndone", "done"])
    judge = Judge({"task_done": 0.1})
    session = JudgedBoard(planner, judge, rounds=5)

    report = session.handle("play a game", "en")

    assert report.finished and session.ex.ran == ["press #1"]
    assert report.judge_objections == 2 and report.judge_overruled == 1
