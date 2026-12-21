from __future__ import annotations

from runtime.progress.tracker import STUCK
from tests.support.progress_fakes import Replay

BLOCKED = [["Score 4"]] * 5


def test_a_reply_that_goes_in_circles_gives_the_planner_a_turn_before_the_task_is_given_up() -> None:
    session = Replay([*BLOCKED, ["Score 8"]], ["\n".join(["key left", "key up"] * 3), "key down", "done"])

    report = session.handle("play until the end", "en")

    assert session.ex.lines == ["key left", "key up", "key left", "key up", "key down"]
    assert "2 action(s) repeated 2 times" in str(session.brain.histories[1])
    assert report.finished and not report.error


def test_a_planner_that_keeps_going_in_circles_is_still_stopped() -> None:
    session = Replay(BLOCKED, ["\n".join(["key left", "key up"] * 3)] * 4)

    report = session.handle("play until the end", "en")

    assert session.ex.lines == ["key left", "key up"] * 3
    assert report.error == STUCK


def test_a_requested_number_of_presses_is_not_a_circle() -> None:
    session = Replay([["Window"]], ["\n".join(["key cmd+n"] * 5), "done"])

    session.handle("open five tabs", "en")

    assert session.ex.lines == ["key cmd+n"] * 5
