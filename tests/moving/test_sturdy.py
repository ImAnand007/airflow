from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PIL import Image

from runtime import request
from runtime.actions import Action
from runtime.aiming import telling as aiming
from runtime.errors import BrainError
from runtime.mishaps import MOST_REPLIES_CUT, REPLY_CUT
from runtime.moving import telling
from runtime.revision import Revision
from runtime.snapshot import Snapshot
from tests.moving.worlds import Hands, LivePixels, LiveSession, Planner, crawling, page
from tests.support.waiting import wait_until
from tests.wordwait.test_session import PREPARED, Page, cued

LINES = {"steer": "steer #1 900 300", "place": "place #1 600 0", "aim": "aim #1 660 500 900 200"}
BROKE = "Something in Airflow failed, so I could not finish."


@pytest.fixture(autouse=True)
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Where the private logs of a test go."""
    monkeypatch.setenv("AIRFLOW_LOGS", str(tmp_path))

    return tmp_path


def faults(folder: Path) -> list[dict[str, object]]:
    """What the private log says broke."""
    log = folder / "failures.jsonl"

    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


class BlindToLoops(LivePixels):
    """A window whose pictures come well for the planner and the watch, and break for what looks many times a second."""

    def grab_window(self, window_number: int, part: list[float] | None = None) -> Image.Image:
        if part is not None:
            return Unreadable()

        return super().grab_window(window_number)

    def pointer_fitted_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object | None:
        if isinstance(image, Unreadable):
            return image

        return super().pointer_fitted_picture(image, frame, size)


class Unreadable:
    """What Pillow gives when a picture has no pixels left: it fails only once it is read."""

    def convert(self, mode: str) -> object:
        raise ZeroDivisionError("a page said 4 8 15")


class BrokenHands(Hands):
    """Hands whose keys fail in a way nobody expects."""

    def _press(self, combo: str) -> bool:
        raise ZeroDivisionError("a page said 4 8 15")


@pytest.mark.parametrize("verb", LINES)
def test_a_loop_that_breaks_costs_its_line_and_the_task_goes_on(verb: str, folder: Path) -> None:
    session = LiveSession("look", LINES[verb], LINES[verb], "press #1 100 100", "done")
    session.pixels = BlindToLoops(crawling)

    report = session.handle("take it to the exit", "en")

    history = session.brain.turns[-1]["history"]
    told = [line for line in history if line.startswith(f"{verb} #1")]
    assert report.finished and not report.error
    assert len(told) == 2 and "failed in the middle of it" in told[0] and "can no longer" in told[1]
    assert any(line.startswith("press #1 100 100") for line in history)
    assert [fault["guard"] for fault in faults(folder)].count(verb) == 1


def test_the_log_says_where_it_broke_and_not_what_the_screen_said(folder: Path) -> None:
    LiveSession("look", LINES["steer"], "done", hands=BrokenHands).handle("take it to the exit", "en")

    [fault] = faults(folder)
    assert fault["error"] == "ZeroDivisionError" and "4 8 15" not in json.dumps(fault)
    assert any(place.startswith("runtime.steering.pilot:") for place in fault["frames"])


def test_a_loop_that_broke_is_not_offered_again() -> None:
    session = LiveSession("look", LINES["steer"], "look", "done", hands=BrokenHands)

    session.handle("play the game", "en")

    before, after = session.brain.turns[1]["notes"], session.brain.turns[2]["notes"]
    assert telling.hint(before) == telling.STEER and telling.hint(after) == telling.PLAN_AHEAD


def test_aiming_is_not_offered_again_once_it_broke() -> None:
    notes = [f"{aiming.clicktrail.PICTURE_NOTE} #1. {telling.CANNOT.format(verb='aim')}"]
    history = [f"{LINES['aim']}   -> failed"]

    assert aiming.advice(history, notes, is_activity=True) == ""
    assert "aim #N" not in request.user_message("en", "play the game", page(), history, notes=notes, cloud=True)


def test_a_stop_while_a_loop_breaks_is_a_stop() -> None:
    session = LiveSession("look", LINES["steer"], "press #1 5 5", "done")

    def press(combo: str) -> bool:
        session.ex.stop.set()
        raise RuntimeError(combo)

    session.ex._press = press
    report = session.handle("take it to the exit", "en")

    assert report.stopped and len(session.brain.turns) == 2


def test_a_wait_that_breaks_runs_nothing_under_it(folder: Path) -> None:
    session = LiveSession("wait #1 350 500\nkey space", "done")
    session.reader.pump = lambda seconds: {}[seconds]

    report = session.handle("press space when it gets there", "en")

    assert report.finished and session.ex.ran == []
    assert any("failed to tell when to send it" in line for line in session.brain.turns[1]["history"])


def test_a_wait_for_words_that_breaks_runs_nothing_under_it() -> None:
    def broken(now: float, ran: list[str]) -> str:
        if now > 3:
            raise KeyError(now)
        return cued(now, ran)

    session = Page(broken, PREPARED)

    session.ask_it()

    assert session.ran_at == []


class BrokenReply(Planner):
    """A planner whose replies break while they are read, the first ones or all of them."""

    def __init__(self, replies: tuple[str, ...], broken: int, error: Exception, made: Planner) -> None:
        super().__init__(replies, made.pixels, slow_turns=1)
        self.broken, self.error = broken, error

    def plan(self, lang: str, transcript: str, snapshot: Snapshot, history: list[str], notes: list[str] | None = None,
             picture: str | None = None, system: str | None = None) -> Iterator[Action]:
        yield from super().plan(lang, transcript, snapshot, history, notes, picture, system)
        if len(self.turns) <= self.broken:
            raise self.error


def broken_replies(*replies: str, broken: int, error: Exception) -> LiveSession:
    session = LiveSession()
    session.brain = BrokenReply(replies, broken, error, session.brain)

    return session


def test_a_reply_that_breaks_costs_the_rest_of_it_and_the_planner_is_told() -> None:
    session = broken_replies("press #1 100 100", "done", broken=1, error=TypeError("cannot unpack"))

    report = session.handle("open the board", "en")

    assert report.finished and len(session.ex.ran) == 1
    assert session.brain.turns[1]["history"][-1] == REPLY_CUT


def test_what_the_planner_failed_at_is_no_mishap_of_this_mac() -> None:
    session = broken_replies("press #1 100 100", broken=9, error=BrainError("refused", 401))

    report = session.handle("open the board", "en")

    assert len(session.brain.turns) == 1 and "account" in report.error


def test_replies_that_break_every_time_end_the_task_with_a_word_and_not_the_app() -> None:
    session = broken_replies(*["wait"] * 0, broken=99, error=TypeError("cannot unpack"))
    session.brain.replies = [""] * 20

    report = session.handle("open the board", "en")

    assert report.error == BROKE == report.answer
    assert not report.finished and len(session.brain.turns) <= 2 * MOST_REPLIES_CUT


def broken_once(session: LiveSession, name: str, of: int) -> None:
    """Have one method of a session fail the n-th time it is called, and only then."""
    call: Callable[..., object] = getattr(session, name)
    calls: list[int] = []

    def fails(*given: object, **named: object) -> object:
        calls.append(1)
        if len(calls) == of:
            raise AttributeError(name)
        return call(*given, **named)

    setattr(session, name, fails)


def test_a_fault_anywhere_in_a_turn_starts_the_request_again_from_what_was_done() -> None:
    session = LiveSession("look", "press #1 100 100\nlook", "press #1 200 200\nlook", "done", slow_turns=9)
    broken_once(session, "_observe", 3)

    report = session.handle("open the board", "en")

    history = session.brain.turns[2]["history"]
    assert report.finished and [line for line, *_ in session.ex.ran] == ["press #1 100 100", "press #1 200 200"]
    assert any(line.startswith("press #1 100 100") for line in history) and "starts again on this request" in history[-1]
    assert report.executed == ["press #1 100 100", "press #1 200 200"]


def test_a_request_whose_words_changed_meanwhile_does_not_start_again() -> None:
    session = LiveSession("look", "press #1 100 100", "done")
    session.revision = Revision(session.ex.stop)
    observe, calls = session._observe, []

    def fails_once(*given: object) -> bool:
        calls.append(given)
        if len(calls) > 1:
            return observe(*given)
        session.revision.change()
        raise AttributeError

    session._observe = fails_once
    session.handle("open the board", "en")

    assert len(session.brain.turns) == 0 and session.ex.ran == []


def test_a_request_starts_again_only_once() -> None:
    session = LiveSession(*["press #1 100 100"] * 9)

    def fails(*_: object) -> bool:
        raise AttributeError

    session._observe = fails
    report = session.handle("open the board", "en")

    assert report.error == BROKE


def test_what_was_spent_before_a_fault_counts_against_the_limit_of_the_request() -> None:
    session = LiveSession()
    session.used_usd = 7.0

    budget = session._budget(6)
    budget.most_usd = 10.0

    assert not budget.is_spent(0.0, 2.9) and budget.is_spent(0.0, 3.0)


def test_no_thread_of_a_task_outlives_it() -> None:
    import threading

    before = set(threading.enumerate())
    session = LiveSession("look", LINES["steer"], "look", "done")
    session.handle("play the game", "en")

    assert wait_until(lambda: set(threading.enumerate()) <= before)
