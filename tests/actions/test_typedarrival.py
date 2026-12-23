from __future__ import annotations

import pytest

from runtime import livefield
from runtime.actions import parse
from runtime.chainfollow import ChainState, follow_chain
from runtime.executor import DONE, Result
from runtime.revision import Reply
from runtime.safety import StopFlag
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot
from tests.actions.test_chainselection import APP, PAGE, Hands

SETTLE_IN_SECONDS = 0.08


class Accessibility:
    def __init__(self, held: list[str]) -> None:
        self.held = held

    def attr_raw(self, handle: object, name: str) -> str:
        return self.held.pop(0) if len(self.held) > 1 else self.held[0]


class Reader:
    def __init__(self, held: list[str]) -> None:
        self.ax = Accessibility(held)
        self.waited = 0.0

    def pump(self, seconds: float) -> None:
        self.waited += seconds


class Host:
    chain_settle_s = SETTLE_IN_SECONDS
    generation = 0

    def __init__(self, screen: Snapshot, held: list[str]) -> None:
        self.reader, self.ex, self.screen = Reader(held), Hands(), screen

    def monotonic(self) -> float:
        return self.reader.waited

    def _once_it_answers(self, snapshot: Snapshot, pressed: object, next_one: object = None) -> Snapshot:
        return snapshot

    def _read_front(self, heard: object) -> Snapshot:
        return self.screen


class FocusHost:
    def __init__(self, focused: list[object]) -> None:
        self.stop, self.focused, self.asked = StopFlag(), focused, 0

    def _live_focused_handle(self, snapshot: Snapshot | None) -> object:
        self.asked += 1
        return self.focused.pop(0) if len(self.focused) > 1 else self.focused[0]


def _waited(held: list[str], secure: bool = False) -> float:
    name = Element(1, "AXTextField", "textfield", "Name", handle="name", in_web=True, secure=secure)
    screen = Snapshot(APP, "Form", [name, Element(2, "AXTextField", "textfield", "City", handle="city", in_web=True)],
                      binding=PAGE)
    lines = iter(parse('type #1 "Ana"\ntype #2 "Oslo"'))
    state = ChainState(action=next(lines), plan=lines, progress=None, picture=None, pictures=None, snapshot=screen,
                       reply=Reply(0, screen), heard=None, pressed=None, ran=1, chain_limit=12, is_browser=True,
                       result=Result(DONE, "type"), report=Report("en", "fill it"), history=[], cloud=True, started=0.0)
    host = Host(screen, held)

    assert follow_chain(host, state).action is not None
    return host.reader.waited


def test_the_next_field_is_reached_as_soon_as_the_last_one_shows_its_text() -> None:
    assert _waited(["Ana"]) == 0.0
    assert _waited(["", "An", "Ana"]) == pytest.approx(2 * livefield.POLL_IN_SECONDS)


@pytest.mark.parametrize(("held", "secure"), [(["(Ana)"], False), (["Ana"], True)])
def test_a_field_that_does_not_show_its_text_is_given_the_whole_wait(held: list[str], secure: bool) -> None:
    assert _waited(held, secure) == pytest.approx(SETTLE_IN_SECONDS, abs=livefield.POLL_IN_SECONDS)


def test_typing_starts_as_soon_as_the_control_says_it_has_the_keyboard() -> None:
    host = FocusHost([None, "other", "name"])

    livefield.wait_for_focus(host, Element(1, "AXTextField", "textfield", "Name", handle="name"), None)

    assert host.asked == 3
