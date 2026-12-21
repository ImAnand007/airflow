from __future__ import annotations

import pytest

from runtime import longtask, otherside
from runtime.axtree import Snapshot
from runtime.progress.screen import Screen
from runtime.safety import StopFlag

from tests.support.longtask_fakes import BoardSession, Hands, Planner, Quiet, board


class Stopping(Quiet):
    def __init__(self, stop: StopFlag, after: int) -> None:
        super().__init__()
        self.stop, self.after = stop, after

    def pump(self, seconds: float) -> None:
        """Pump and, once the person has waited long enough, stop the task as if they had."""
        super().pump(seconds)
        if len(self.pumped) >= self.after:
            self.stop.set()


class Opponent(Quiet):
    def __init__(self, move_after: int) -> None:
        super().__init__()
        self.move_after, self.moved = move_after, False

    def pump(self, seconds: float) -> None:
        """Pump and, once the other side has had time, let it move on the board."""
        super().pump(seconds)
        self.moved = self.moved or len(self.pumped) >= self.move_after


class Recording(Hands):
    def __init__(self) -> None:
        super().__init__()
        self.boards: list[tuple[str, ...]] = []

    def run(self, action, snap, lang, wait=True):
        """Record the screen each action ran on, then run it."""
        self.boards.append(tuple(snap.texts))
        return super().run(action, snap, lang, wait)


class UnchangedUntilTheOpponentMoves(BoardSession):
    def _read_front(self, heard: object) -> Snapshot:
        shown = board()
        shown.texts = [f"Counter: {int(self.reader.moved)}"]
        return shown


class StopsAfterASlice(Quiet):
    def __init__(self) -> None:
        super().__init__()
        self.stopped = False

    def pump(self, seconds: float) -> None:
        super().pump(seconds)
        self.stopped = True


def test_a_long_task_keeps_waiting_for_a_slow_opponent() -> None:
    planner = Planner(["long\npress #1"] + ["wait"] * 50)
    session = BoardSession(planner, rounds=8)
    session.reader = Stopping(session.ex.stop, after=8)

    report = session.handle("play a game", "en")

    assert report.stopped and not report.error and not report.finished
    assert len(planner.turns) == 2


def test_a_long_task_does_not_ask_the_planner_again_while_the_screen_is_unchanged() -> None:
    planner = Planner(["long\npress #1"] + ["wait"] * 10)
    session = BoardSession(planner)
    session.advancing = False
    session.reader = Stopping(session.ex.stop, after=5)

    report = session.handle("play a game", "en", max_rounds=longtask.AutomaticTurns(4))

    assert report.stopped and len(planner.turns) == 2


def test_a_long_task_does_not_ask_the_planner_again_after_it_moved() -> None:
    planner = Planner(["long\npress #1"] + ["wait"] * 50)
    session = BoardSession(planner, rounds=8)
    session.reader = Stopping(session.ex.stop, after=20)

    report = session.handle("play a game", "en", max_rounds=longtask.AutomaticTurns(4))

    assert report.stopped and len(planner.turns) == 2


def test_a_long_task_asks_the_planner_again_when_the_other_side_moves() -> None:
    planner = Planner(["long\npress #1", "wait", "press #2"])
    session = UnchangedUntilTheOpponentMoves(planner)
    session.ex = Recording()
    session.reader = Opponent(move_after=20)

    session.handle("play a game", "en", max_rounds=longtask.AutomaticTurns(4))

    assert session.ex.ran == ["press #1", "press #2"]
    assert session.ex.boards == [("Counter: 0",), ("Counter: 1",)]
    assert len(planner.turns) == 5


def test_a_recheck_does_not_spend_the_picture_the_planner_needs() -> None:
    planner = Planner(["long\npress #1", "wait", "press #2"])
    session = UnchangedUntilTheOpponentMoves(planner)
    session.seeing = True
    session.reader = Opponent(move_after=2400)

    session.handle("play a game", "en", max_rounds=longtask.AutomaticTurns(4))

    assert len(planner.turns) == 5
    assert all(turn["picture"] is not None for turn in planner.turns[:4])


def test_a_long_wait_gives_the_host_no_more_than_a_slice_at_a_time() -> None:
    planner = Planner(["long\npress #1"] + ["wait"] * 50)
    session = BoardSession(planner, rounds=8)
    session.reader = Stopping(session.ex.stop, after=20)

    session.handle("play a game", "en", max_rounds=longtask.AutomaticTurns(4))

    assert session.reader.pumped
    assert max(session.reader.pumped) <= otherside.SLICE_SECONDS


def test_a_wait_stops_at_the_time_ceiling() -> None:
    reader = Quiet()
    budget = longtask.Budget(4, 16, limits={"longest_s": 10.0})
    other_side = otherside.OtherSide(reader, lambda: False, budget)

    other_side.pause(8.0, elapsed=9.5)

    assert sum(reader.pumped) == pytest.approx(0.5)


def test_a_stop_ends_a_wait_after_one_slice() -> None:
    reader = StopsAfterASlice()
    budget = longtask.Budget(4, 16, limits={"longest_s": 600.0})
    other_side = otherside.OtherSide(reader, lambda: reader.stopped, budget)

    other_side.pause(16.0, elapsed=0.0)

    assert reader.pumped == [otherside.SLICE_SECONDS]


def test_a_long_task_waits_longer_each_time_up_to_a_ceiling() -> None:
    budget = longtask.Budget(4, 16, limits={"wait_s": 1.0, "wait_backoff": 2.0, "wait_ceiling_s": 4.0})
    budget.lengthen()

    seconds = [budget.wait() for _ in range(6)]

    assert seconds == [1.0, 2.0, 4.0, 4.0, 4.0, 4.0]


def test_a_wait_never_overflows_a_backoff_that_grows_faster_than_the_ceiling() -> None:
    budget = longtask.Budget(4, 16, limits={"wait_s": 1.0, "wait_backoff": 1.0e+100, "wait_ceiling_s": 16.0})
    budget.lengthen()

    seconds = [budget.wait() for _ in range(6)]

    assert seconds == [1.0, 16.0, 16.0, 16.0, 16.0, 16.0]


def test_an_ordinary_task_still_gives_up_after_its_consecutive_waits() -> None:
    budget = longtask.Budget(4, 16, limits={"wait_s": 1.0, "most_waits": 2})

    seconds = [budget.wait() for _ in range(3)]

    assert seconds == [1.0, 1.0, None]


def test_the_shipped_long_task_limits_name_the_wait_backoff() -> None:
    limits = longtask.settings()

    assert float(limits["wait_backoff"]) > 1
    assert float(limits["wait_ceiling_s"]) >= float(limits["wait_s"])


def test_a_hold_pauses_the_seconds_it_was_given_in_slices() -> None:
    reader = Quiet()
    budget = longtask.Budget(4, 16, limits={"longest_s": 600.0})
    other_side = otherside.OtherSide(reader, lambda: False, budget, read_window=lambda: board())
    other_side.quick_screen = Screen.read(board(), None)

    other_side.hold(0.75, 0.0, [])

    assert sum(reader.pumped) == 0.75
    assert max(reader.pumped) == otherside.SLICE_SECONDS


def test_a_hold_ends_as_soon_as_the_window_changes() -> None:
    reader = Quiet()
    budget = longtask.Budget(4, 16, limits={"longest_s": 600.0})
    changed = board()
    changed.texts = ["Counter: 1"]
    other_side = otherside.OtherSide(reader, lambda: False, budget, read_window=lambda: changed)
    other_side.quick_screen = Screen.read(board(), None)

    other_side.hold(1.0, 0.0, [])

    assert sum(reader.pumped) == otherside.SLICE_SECONDS


class Held:
    def __init__(self, current: Screen) -> None:
        self.current, self.history, self.delayed = current, [], False

    def expect_delayed_effect(self) -> bool:
        self.delayed = True
        return False


def test_a_hold_starts_from_the_same_quick_read_it_compares_against() -> None:
    reader = Quiet()
    budget = longtask.Budget(4, 16, limits={"longest_s": 600.0})
    planned, quick = board(), board()
    planned.elements[0].kind = "menuitem"
    other_side = otherside.OtherSide(reader, lambda: False, budget, read_window=lambda: quick)

    other_side.began(Held(Screen.read(planned, None)), None)
    other_side.hold(0.75, 0.0, [])

    assert sum(reader.pumped) == 0.75
