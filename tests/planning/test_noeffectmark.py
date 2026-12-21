from __future__ import annotations

from runtime.progress.tracker import STUCK
from tests.planning.test_progress import Replay


def test_a_line_that_changed_nothing_is_marked_on_its_result_entry() -> None:
    replay = Replay([["Start"]], ["press #1\ndone", "done"])

    replay.handle("Try", "en")

    assert "press #1   -> done, but nothing on screen changed" in replay.brain.histories[1]


def test_every_line_of_a_reply_that_changed_nothing_is_marked() -> None:
    replay = Replay([["Start"]], ["press #1\npress #2", "done"])

    replay.handle("Try", "en")

    marked = [line for line in replay.brain.histories[1] if line.startswith("press #")]
    assert marked == [
        "press #1   -> done, but nothing on screen changed",
        "press #2   -> done, but nothing on screen changed",
    ]


def test_a_line_that_changed_the_screen_keeps_its_result_entry() -> None:
    replay = Replay([["Start"], ["Completed"]], ["press #1", "done"])

    replay.handle("Try", "en")

    assert replay.brain.histories[1][0] == "press #1"


def test_a_repeated_pair_that_changed_nothing_still_ends_the_task() -> None:
    pair = "press #1\npress #2"
    replay = Replay([["Start"]], [pair] * 4)

    report = replay.handle("Try", "en")

    assert report.error == STUCK and not report.finished
    assert replay.ex.lines == ["press #1", "press #2"] * 3
