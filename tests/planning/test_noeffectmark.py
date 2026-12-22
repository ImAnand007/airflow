from __future__ import annotations

from runtime.actions import parse_line
from runtime.progress.effectmark import NO_EFFECT_MARK
from runtime.progress.goals import parse_goal
from runtime.progress.tracker import STUCK, Progress
from runtime.session_types import Report
from tests.support.longtask_fakes import board
from tests.support.progress_fakes import Replay


def test_a_line_that_changed_nothing_is_marked_on_its_result_entry() -> None:
    replay = Replay([["Start"]], ["press #1\ndone", "done"])

    replay.handle("Try", "en")

    assert 'press #1 (button "1")   -> done, but nothing on screen changed' in replay.brain.histories[1]


def test_every_line_of_a_reply_that_changed_nothing_is_marked() -> None:
    replay = Replay([["Start"]], ["press #1\npress #2", "done"])

    replay.handle("Try", "en")

    marked = [line for line in replay.brain.histories[1] if line.startswith("press #")]
    assert marked == [
        'press #1 (button "1")   -> done, but nothing on screen changed',
        'press #2 (button "2")   -> done, but nothing on screen changed',
    ]


def test_a_line_that_changed_the_screen_says_what_it_brought_up() -> None:
    replay = Replay([["Start"], ["Completed"]], ["press #1", "done"])

    replay.handle("Try", "en")

    assert replay.brain.histories[1][0] == 'press #1 (button "1")   -> brought up: Completed'


def test_a_repeated_pair_that_changed_nothing_still_ends_the_task() -> None:
    pair = "press #1\npress #2"
    replay = Replay([["Start"]], [pair] * 4)

    report = replay.handle("Try", "en")

    assert report.error == STUCK and not report.finished
    assert replay.ex.lines == ["press #1", "press #2"] * 3


def test_a_readback_that_confirms_the_action_takes_the_no_effect_mark_back() -> None:
    report = Report(lang="en", transcript="Press until the counter says 2")
    history = ["press #1"]
    progress = Progress(report, history, parse_goal(report.transcript, "en"))
    start = board()
    start.texts = ["Counter: 1"]
    progress.observe(start)
    progress.applied(parse_line("press #1"), start, entry=0)
    progress.observe(start)

    assert history[0].endswith(NO_EFFECT_MARK)

    later = board()
    later.texts = ["Counter: 2"]
    progress.observe(later)

    assert not history[0].endswith(NO_EFFECT_MARK)
