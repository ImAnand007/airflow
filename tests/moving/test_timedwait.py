from __future__ import annotations

import pytest

from runtime.actions import ParseError, parse, parse_line
from runtime.longtask import AutomaticTurns
from runtime.moving.limits import LONGEST_WAIT_IN_SECONDS
from runtime.result import Result
from runtime.snapshot import Snapshot
from tests.moving.fakes import Clock
from tests.support.longtask_fakes import BoardSession, Hands, Planner


@pytest.mark.parametrize(("line", "seconds"), [("wait 0.8", 0.8), ("wait 2", 2.0), ("wait .5", 0.5), ("wait 1.50s", 1.5)])
def test_a_wait_may_name_the_seconds_before_the_next_line(line: str, seconds: float) -> None:
    action = parse_line(line)

    assert action.verb == "wait" and action.seconds == seconds
    assert parse_line(action.line()).seconds == seconds


def test_a_wait_with_no_seconds_is_the_wait_for_a_change() -> None:
    assert parse_line("wait").seconds is None
    assert parse_line("wait").line() == "wait"


def test_a_wait_may_name_the_point_of_the_picture_whose_change_the_next_line_waits_for() -> None:
    action = parse_line("wait #1 350 729")

    assert action.is_trap and (action.target, action.start) == (1, (350, 729))
    assert (action.seconds, action.awaited, action.line()) == (None, "", "wait #1 350 729")


@pytest.mark.parametrize("line", ["wait soon", "wait -1", "wait 1 2", "wait .", "wait 99999", "wait #3 1", "wait #3", "wait 350 729"])
def test_anything_else_after_a_wait_is_not_an_action(line: str) -> None:
    with pytest.raises(ParseError):
        parse_line(line)


class TimedHands(Hands):
    def __init__(self, clock: Clock) -> None:
        super().__init__()
        self.clock = clock
        self.times: list[float] = []

    def run(self, action, snap, lang, wait=True) -> Result:
        self.times.append(self.clock.now)
        return super().run(action, snap, lang, wait)


class TimedBoard(BoardSession):
    def __init__(self, *replies: str) -> None:
        super().__init__(Planner(replies))
        self.clock = Clock()
        self.reader, self.ex, self.monotonic = self.clock, TimedHands(self.clock), self.clock

    def _settled(self, snap: Snapshot, heard: object, read_back: bool = False) -> Snapshot:
        return self._read_front(heard)

    def told(self, turn: int) -> list[str]:
        return self.brain.turns[turn]["history"]


def test_the_lines_of_a_reply_run_at_the_times_it_gives() -> None:
    board = TimedBoard("key down\nwait 1.5\nkey left\nwait 0.4\nkey up\nlook", "done")

    board.handle("steer it to the exit", "en", max_rounds=AutomaticTurns(4))

    first, second, third = board.ex.times
    assert board.ex.ran == ["key down", "key left", "key up"]
    assert second - first == pytest.approx(1.5)
    assert third - second == pytest.approx(0.4)


def test_a_wait_before_the_first_line_counts_from_the_moment_the_reply_was_asked_on() -> None:
    board = TimedBoard("wait 2\nkey down\nlook", "done")

    board.handle("steer it to the exit", "en", max_rounds=AutomaticTurns(4))

    assert board.ex.times == [pytest.approx(102.0)]


def test_a_reply_that_ends_with_a_timed_wait_is_followed_by_another_turn() -> None:
    board = TimedBoard("key down\nwait 1", "done")

    board.handle("steer it to the exit", "en", max_rounds=AutomaticTurns(4))

    assert len(board.brain.turns) == 2
    assert "wait 1" in board.told(1)


def test_a_wait_that_is_too_long_ends_the_reply_and_says_why() -> None:
    board = TimedBoard(f"key down\nwait {LONGEST_WAIT_IN_SECONDS + 1:g}\nkey up\nlook", "done")

    board.handle("steer it to the exit", "en", max_rounds=AutomaticTurns(4))

    assert board.ex.ran == ["key down"]
    assert any("not waited" in line for line in board.told(1))


def test_the_waits_of_one_reply_are_limited_together() -> None:
    board = TimedBoard("key down\n" + "wait 9\nkey up\n" * 4 + "look", "done")

    board.handle("steer it to the exit", "en", max_rounds=AutomaticTurns(4))

    assert board.ex.ran == ["key down", "key up", "key up"]


def test_a_stop_during_a_timed_wait_leaves_the_next_line_undone() -> None:
    board = TimedBoard("key down\nwait 3\nkey up\nlook", "done")
    pump = board.clock.pump

    def pump_and_stop(seconds: float) -> None:
        pump(seconds)
        if board.clock.now > 101.0:
            board.ex.stop.set()

    board.clock.pump = pump_and_stop
    report = board.handle("steer it to the exit", "en", max_rounds=AutomaticTurns(4))

    assert board.ex.ran == ["key down"]
    assert report.stopped and board.clock.now < 101.2


def test_a_timed_wait_is_not_a_turn_lost_to_the_other_side() -> None:
    board = TimedBoard(*["long\nkey down\nlook", *["wait 0.5\nkey up"] * 4, "done"])

    board.handle("steer it to the exit", "en", max_rounds=AutomaticTurns(8))

    assert not any(line.startswith("wait   ->") for line in board.told(-1))


def test_a_list_of_timed_lines_is_read_whole() -> None:
    assert [action.line() for action in parse("key down\nwait 1.4\nkey left\nlook")] == [
        "key down", "wait 1.4", "key left", "look"]
