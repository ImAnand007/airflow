from __future__ import annotations

import threading
from collections.abc import Iterator
from contextvars import ContextVar

import pytest

from runtime.actions import Action, parse
from runtime.errors import Interrupted
from runtime.intelligence.interruptible import InterruptibleReply

REPLY = "press #1\npress #2\ntype #3 \"text\"\ndone"
PLACE: ContextVar[str] = ContextVar("place", default="nowhere")


class Wanted:
    def __init__(self) -> None:
        self.is_wanted = True

    def check(self) -> None:
        if not self.is_wanted:
            raise Interrupted("no longer wanted")


class Lines:
    def __init__(self, silence: threading.Event | None = None) -> None:
        self.silence = silence
        self.read: list[str] = []
        self.endings: list[str] = []

    def __call__(self) -> Iterator[Action]:
        try:
            for action in parse(REPLY):
                self.read.append(action.line())
                yield action
                if self.silence is not None:
                    self.silence.wait(20)
        except GeneratorExit:
            self.endings.append("closed")
            raise
        finally:
            self.endings.append("over")


def test_a_reply_comes_whole_and_in_order() -> None:
    lines = Lines()

    assert [action.line() for action in InterruptibleReply(lines(), Wanted().check)] == REPLY.split("\n")
    assert lines.endings == ["over"]


def test_a_line_is_only_read_when_it_is_asked_for() -> None:
    lines = Lines()
    reply = InterruptibleReply(lines(), Wanted().check)

    next(reply)
    assert lines.read == ["press #1"]
    reply.close()

    assert lines.read == ["press #1"]
    assert lines.endings == ["closed", "over"]


def test_what_the_reply_raises_is_raised_where_its_line_is_awaited() -> None:
    def failing() -> Iterator[Action]:
        yield from parse("press #1")
        raise ValueError("lost")

    reply = InterruptibleReply(failing(), Wanted().check)
    next(reply)

    with pytest.raises(ValueError, match="lost"):
        next(reply)
    reply.close()


def test_a_reply_is_read_in_the_context_of_whoever_asks_for_it() -> None:
    places: list[str] = []

    def lines() -> Iterator[Action]:
        places.append(PLACE.get())
        yield from parse("done")

    token = PLACE.set("here")
    list(InterruptibleReply(lines(), Wanted().check))
    PLACE.reset(token)

    assert places == ["here"]


def test_a_silent_reply_is_left_and_closes_itself_once_it_goes_on() -> None:
    silence, wanted = threading.Event(), Wanted()
    lines = Lines(silence)
    ended: list[str] = []
    reply = InterruptibleReply(lines(), wanted.check, lambda: ended.append("program"))
    next(reply)

    wanted.is_wanted = False
    with pytest.raises(Interrupted):
        next(reply)
    reply.close()

    assert reply.is_abandoned and ended == ["program"] and lines.endings == []
    with pytest.raises(StopIteration):
        next(reply)

    silence.set()
    for thread in threading.enumerate():
        if thread.name == "planner-reply":
            thread.join(5)
    assert lines.endings == ["closed", "over"]


def test_the_thread_of_an_abandoned_reply_is_told_to_stop_even_when_requests_are_wanted_again() -> None:
    silence, wanted = threading.Event(), Wanted()
    reply = InterruptibleReply(Lines(silence)(), wanted.check)
    next(reply)
    wanted.is_wanted = False
    with pytest.raises(Interrupted):
        next(reply)

    wanted.is_wanted = True
    with pytest.raises(Interrupted):
        reply.check_awaited()
    silence.set()


def test_a_reply_that_was_never_read_is_closed_without_a_thread() -> None:
    lines = Lines()
    reply = InterruptibleReply(lines(), Wanted().check)

    reply.close()

    assert lines.read == [] and not reply.is_abandoned
