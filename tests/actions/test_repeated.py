from __future__ import annotations

from types import SimpleNamespace

import pytest

from runtime.actions import LineStream, ParseError, parse_line
from runtime.longtask import MAX_REPEATS
from runtime.progress.tracker import Progress
from runtime.repeated import run_times
from runtime.result import DONE, FAILED, STALE, STOPPED, Result
from runtime.session_types import Report
from tests.support.keyfakes import Keyboard, LiveReader, button, snapshot

LINE = "key down x5"


class Reader(LiveReader):
    def __init__(self) -> None:
        super().__init__()
        self.pauses: list[float] = []
        self.on_pause = lambda count: None

    def pump(self, seconds: float) -> None:
        self.pauses.append(seconds)
        self.on_pause(len(self.pauses))


@pytest.fixture
def keyboard() -> Keyboard:
    return Keyboard(Reader())


@pytest.mark.parametrize(("line", "text", "times", "written"), [
    ("key down x5", "down", 5, "key down x5"), ("key Right x 12", "right", 12, "key right x12"),
    ("key cmd+z ×3", "cmd+z", 3, "key cmd+z x3"), ("scroll down x3", "down", 3, "scroll down x3"),
    ("key x", "x", 1, "key x"), ("key x x2", "x", 2, "key x x2"), ("key down x1", "down", 1, "key down"),
])
def test_a_key_or_scroll_line_says_how_many_times(line: str, text: str, times: int, written: str) -> None:
    action = parse_line(line)

    assert (action.text, action.times, action.line()) == (text, times, written)
    assert parse_line(written) == parse_line(action.line())


@pytest.mark.parametrize("line", ["key down x100", "key down x0", "scroll down x100", "scroll x3", "scroll #4 x3"])
def test_a_count_that_makes_no_sense_is_an_error_the_planner_is_told(line: str) -> None:
    with pytest.raises(ParseError):
        parse_line(line)


def test_a_streamed_reply_gives_it_as_one_line() -> None:
    assert [action.line() for action in LineStream().feed("key down x5\nkey enter\n")] == ["key down x5", "key enter"]


def test_every_press_is_sent_with_a_short_pause_between_two(keyboard: Keyboard) -> None:
    result = keyboard.run(parse_line(LINE), snapshot(button(1, "Next", "b")), "en")

    assert (result.status, result.action) == (DONE, LINE)
    assert keyboard.pressed == ["down"] * 5 and len(keyboard.reader.pauses) == 4


def test_a_stop_between_two_ends_the_rest_and_says_how_many_ran(keyboard: Keyboard) -> None:
    keyboard.reader.on_pause = lambda count: keyboard.stop.set() if count == 2 else None

    result = keyboard.run(parse_line(LINE), snapshot(button(1, "Next", "b")), "en")

    assert result.status == STOPPED and result.detail == "it ran 2 of 5 times"
    assert keyboard.pressed == ["down"] * 2


def test_another_app_coming_to_the_front_ends_the_rest_and_is_not_told_as_nothing_sent(keyboard: Keyboard) -> None:
    def another(count: int) -> None:
        if count == 3:
            keyboard.reader.front = lambda: {"name": "Other", "bundle_id": "com.example.other", "pid": 99}

    keyboard.reader.on_pause = another

    result = keyboard.run(parse_line(LINE), snapshot(button(1, "Next", "b")), "en")

    assert result.status == FAILED and result.detail.startswith("it ran 3 of 5 times: ")
    assert keyboard.pressed == ["down"] * 3


@pytest.mark.parametrize(("fails_at", "status"), [(1, STALE), (3, FAILED)])
def test_what_does_not_go_is_not_tried_again_and_is_stale_only_when_none_was_sent(fails_at: int, status: str) -> None:
    done = []

    def act() -> Result:
        done.append(1)
        return Result(STALE if len(done) == fails_at else DONE, LINE, "gone" if len(done) == fails_at else "")

    result = run_times(SimpleNamespace(pump=lambda seconds: None), parse_line("key a x3"), act)

    assert len(done) == fails_at and result.status == status
    assert result.detail == f"it ran {fails_at - 1} of 3 times: gone"


def test_a_line_done_once_keeps_its_own_detail() -> None:
    result = run_times(SimpleNamespace(pump=lambda seconds: None), parse_line("key a"), lambda: Result(STALE, "key a", "gone"))

    assert result.detail == "gone"


def test_a_shortcut_the_request_counts_is_counted_with_its_times() -> None:
    screen = snapshot(button(1, "Tab", "b"))
    progress = Progress(Report("en", f"open {MAX_REPEATS} tabs"), [], None)
    progress.observe(screen)
    progress.applied(parse_line(f"key cmd+t x{MAX_REPEATS}"), screen)
    progress.observe(screen)

    assert not progress.can_run(parse_line("key cmd+t"), screen)
