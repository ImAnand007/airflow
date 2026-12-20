"""The client is told when a judge request for the current task is in flight."""
from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.judging.desk import Desk
from tests.planning.test_judging_completion import Judge, judging_for
from tests.planning.test_longtask import BoardSession, Planner

SURFACE = Element(1, "AXImage", "canvas", "drawing surface 600 wide 400 high", handle="surface",
                  frame=[0.0, 100.0, 600.0, 400.0], in_web=True)
FIELD = Element(2, "AXTextField", "textfield", "Search", handle="field")


def drawing() -> Snapshot:
    return Snapshot(app={"name": "Board", "bundle_id": "test.board", "pid": 3}, window="Board",
                    elements=[SURFACE, FIELD], binding=Binding("board"))


class FailingJudge(Judge):
    def decide(self, questions, evidence, timeout_in_seconds: float) -> list:
        raise RuntimeError("the judge is unavailable")


class SignalledSession(BoardSession):
    def __init__(self, brain: Planner, judge: Judge, rounds: int = 3, sheet: bool = False) -> None:
        super().__init__(brain, rounds)
        self._judging = Desk(brain, judging_for(judge))
        self.sheet = sheet
        self.checking: list[bool] = []
        self.on_checking = self.checking.append

    def _read_front(self, heard: object) -> Snapshot:
        if self.sheet and self.ex.ran:
            return replace(drawing(), dialog="sheet", scope="sheet")

        return drawing()

    def _window_only(self) -> Snapshot:
        return self._read_front(None)

    def _write(self, report) -> None:
        self.judging.record(report)


def test_a_completion_check_is_told_when_it_starts_and_when_it_ends() -> None:
    session = SignalledSession(Planner(["done"]), Judge({"task_done": 0.9}))

    report = session.handle("play a game", "en")

    assert report.finished
    assert session.checking == [True, False]


def test_a_completion_check_that_needs_another_turn_is_told_like_any_other() -> None:
    session = SignalledSession(Planner(["done", "done"]), Judge({"task_done": 0.2}), rounds=2)

    session.handle("play a game", "en")

    assert session.checking == [True, False, True, False]


def test_a_replan_check_is_told_when_it_starts_and_when_it_ends() -> None:
    judge = Judge({"needs_replan": 0.9, "task_done": 0.9})
    session = SignalledSession(Planner(["press #2\npaste"]), judge, rounds=1, sheet=True)

    session.handle("type in the field", "en")

    assert ("needs_replan", 0.2) in judge.asked
    assert session.checking == [True, False]


def test_the_early_check_is_told_while_the_round_that_started_it_runs() -> None:
    planner = Planner(["press #1", "press #2", "press #3"])
    session = SignalledSession(planner, Judge({"task_done": 0.5}), rounds=3)

    session.handle("play a game", "en")

    assert session.checking == [True, False, True, False]


def test_a_check_that_raises_still_clears_the_signal() -> None:
    planner = Planner(["done"])
    session = SignalledSession(planner, FailingJudge({"task_done": 0.9}))

    with pytest.raises(RuntimeError):
        session.handle("play a game", "en")

    assert session.checking == [True, False]


def test_a_check_with_no_listener_changes_nothing() -> None:
    session = SignalledSession(Planner(["done"]), Judge({"task_done": 0.9}))
    session.on_checking = None

    session.handle("play a game", "en")

    assert session.checking == []
