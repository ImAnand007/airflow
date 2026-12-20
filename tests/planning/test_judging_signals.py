"""The client is told while a judge request for the current task is really in flight."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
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
VISIBLE_GOAL = "set the Volume slider to 75"
NO_VISIBLE_GOAL = "play a game"
WAIT_IN_SECONDS = 1.0


def drawing(bundle: str = "test.board", name: str = "Board") -> Snapshot:
    return Snapshot(app={"name": name, "bundle_id": bundle, "pid": 3}, window=name,
                    elements=[SURFACE, FIELD], binding=Binding("board"))


def wait_until(predicate: Callable[[], bool], timeout_in_seconds: float = WAIT_IN_SECONDS) -> bool:
    """Poll the predicate until it holds or the deadline passes."""
    deadline = time.monotonic() + timeout_in_seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)

    return predicate()


class FailingJudge(Judge):
    def decide(self, questions, evidence, timeout_in_seconds: float) -> list:
        raise RuntimeError("the judge is unavailable")


class HeldJudge(Judge):
    def __init__(self, probabilities: dict[str, float]) -> None:
        super().__init__(probabilities)
        self.release = threading.Event()

    def decide(self, questions, evidence, timeout_in_seconds: float) -> list:
        """Answer only once the test lets the request through."""
        self.release.wait(5.0)

        return super().decide(questions, evidence, timeout_in_seconds)


class PrivateReader:
    def front(self) -> dict:
        return {"name": "Mail", "bundle_id": "com.apple.mail", "pid": 3}

    def pump(self, seconds: float) -> None:
        pass


class SignalledSession(BoardSession):
    def __init__(self, brain: Planner, judge: Judge | None = None, rounds: int = 3) -> None:
        super().__init__(brain, rounds)
        if judge is not None:
            self._judging = Desk(brain, judging_for(judge))
        self.checking: list[bool] = []
        self.on_checking = self.checking.append

    def _read_front(self, heard: object) -> Snapshot:
        return drawing()

    def _window_only(self) -> Snapshot:
        return self._read_front(None)

    def _write(self, report) -> None:
        self.judging.record(report)


class SheetSession(SignalledSession):
    def _read_front(self, heard: object) -> Snapshot:
        if self.ex.ran:
            return replace(drawing(), dialog="sheet", scope="sheet")

        return drawing()


class PrivateSession(SignalledSession):
    def __init__(self, brain: Planner, judge: Judge, rounds: int = 3) -> None:
        super().__init__(brain, judge, rounds)
        self.reader = PrivateReader()

    def _read_front(self, heard: object) -> Snapshot:
        return drawing("com.apple.mail", "Mail")


class WatchingPlanner(Planner):
    def __init__(self, replies: list[str], session: SignalledSession) -> None:
        super().__init__(replies)
        self.session = session
        self.saw_the_check_end: bool | None = None

    def plan(self, lang, transcript, snap, history, notes=None, picture=None, system=None):
        """Record whether the early check of this round ended before the round did."""
        if len(self.turns) == 1:
            self.saw_the_check_end = wait_until(lambda: self.session.checking == [True, False])

        return super().plan(lang, transcript, snap, history, notes=notes, picture=picture, system=system)


@pytest.fixture(autouse=True)
def clean_preferences():
    from runtime import preferences
    preferences.reset()
    yield
    preferences.reset()


def test_a_completion_check_is_told_when_it_starts_and_when_it_ends() -> None:
    session = SignalledSession(Planner(["done"]), Judge({"task_done": 0.9}))

    report = session.handle(NO_VISIBLE_GOAL, "en")

    assert report.finished
    assert session.checking == [True, False]


def test_a_completion_check_that_needs_another_turn_is_told_like_any_other() -> None:
    session = SignalledSession(Planner(["done", "done"]), Judge({"task_done": 0.2}), rounds=2)

    session.handle(NO_VISIBLE_GOAL, "en")

    assert session.checking == [True, False, True, False]


def test_a_replan_check_is_told_when_it_starts_and_when_it_ends() -> None:
    judge = Judge({"needs_replan": 0.9, "task_done": 0.9})
    session = SheetSession(Planner(["press #2\npaste"]), judge, rounds=1)

    session.handle("type in the field", "en")

    assert ("needs_replan", 0.2) in judge.asked
    assert session.checking == [True, False]


def test_a_done_that_ends_the_same_reply_is_told_as_a_check() -> None:
    judge = Judge({"task_done": 0.9})
    session = SignalledSession(Planner(["press #2\ndone"]), judge)

    report = session.handle(NO_VISIBLE_GOAL, "en")

    assert report.finished
    assert [name for name, _ in judge.asked] == ["task_done"]
    assert session.checking == [True, False]


def test_an_early_check_is_told_while_its_request_runs_after_the_round_closed() -> None:
    judge = HeldJudge({"task_done": 0.5})
    session = SignalledSession(Planner(["press #1", "press #2"]), judge, rounds=2)

    session.handle(NO_VISIBLE_GOAL, "en")

    assert session.checking == [True]
    judge.release.set()
    assert wait_until(lambda: session.checking == [True, False])


def test_an_early_check_stops_being_told_before_its_round_closes() -> None:
    session = SignalledSession(Planner(["press #1", "press #2"]), Judge({"task_done": 0.5}), rounds=2)
    planner = WatchingPlanner(["press #1", "press #2"], session)
    session.brain = planner

    session.handle(NO_VISIBLE_GOAL, "en")

    assert planner.saw_the_check_end
    assert session.checking == [True, False]


def test_a_check_that_raises_still_clears_the_signal() -> None:
    session = SignalledSession(Planner(["done"]), FailingJudge({"task_done": 0.9}))

    with pytest.raises(RuntimeError):
        session.handle(NO_VISIBLE_GOAL, "en")

    assert session.checking == [True, False]


def test_a_check_with_no_listener_changes_nothing() -> None:
    session = SignalledSession(Planner(["done"]), Judge({"task_done": 0.9}))
    session.on_checking = None

    session.handle(NO_VISIBLE_GOAL, "en")

    assert session.checking == []


def test_a_goal_verified_locally_is_not_told_as_a_check() -> None:
    judge = Judge({"task_done": 0.9})
    session = SignalledSession(Planner(["done"]), judge)

    session.handle(VISIBLE_GOAL, "en")

    assert judge.asked == []
    assert session.checking == []


def test_a_private_round_is_not_told_as_a_check() -> None:
    judge = Judge({"task_done": 0.9})
    session = PrivateSession(Planner(["done"]), judge)

    session.handle(NO_VISIBLE_GOAL, "en")

    assert judge.asked == []
    assert session.checking == []


def test_a_disabled_judge_is_not_told_as_a_check(tmp_path) -> None:
    from runtime import preferences
    preferences.save(preferences.Preferences(judge=False), str(tmp_path / "settings.json"))
    session = SignalledSession(Planner(["done"]))

    report = session.handle(NO_VISIBLE_GOAL, "en")

    assert report.finished
    assert session.checking == []
