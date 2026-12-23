from __future__ import annotations

import pytest

from runtime.actions import parse
from runtime.chainfollow import LONGEST_MENU_FADE_IN_SECONDS, ChainState, follow_chain
from runtime.executor import DONE, Result
from runtime.revision import Reply, behind_menu
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot
from tests.actions.test_chainselection import APP, PAGE, Hands

FORM = Snapshot(APP, "Order", [
    Element(1, "AXPopUpButton", "popup", "City", handle="city", in_web=True),
    Element(2, "AXTextField", "textfield", "Boxes", handle="boxes", in_web=True)], binding=PAGE)
MENU = Snapshot(APP, "Order", [Element(1, "AXMenuItem", "menuitem", "Lima", handle="lima")], context_menu=True)


class Reader:
    waited = 0.0

    def pump(self, seconds: float) -> None:
        self.waited += seconds


class Host:
    chain_settle_s = 0.0
    generation = 0

    def __init__(self, reads_with_menu: int) -> None:
        self.reader, self.ex, self.reads_with_menu = Reader(), Hands(), reads_with_menu

    def monotonic(self) -> float:
        return self.reader.waited

    def _once_it_answers(self, snapshot: Snapshot, pressed: object, next_one: object = None) -> Snapshot:
        return snapshot

    def _read_front(self, heard: object) -> Snapshot:
        self.reads_with_menu -= 1
        return MENU if self.reads_with_menu >= 0 else FORM


@pytest.mark.parametrize(("reads_with_menu", "goes_on"), [(0, True), (3, True), (10_000, False)])
def test_the_next_field_waits_for_the_menu_of_the_last_choice_to_fade(reads_with_menu: int, goes_on: bool) -> None:
    lines = iter(parse('press menuitem "Lima"\ntype #2 "5"'))
    state = ChainState(action=next(lines), plan=lines, progress=None, picture=None, pictures=None, snapshot=MENU,
                       reply=Reply(0, FORM), heard=None, pressed=None, ran=1, chain_limit=12, is_browser=True,
                       result=Result(DONE, "press"), report=Report("en", "fill it"), history=[], cloud=True, started=0.0)
    host = Host(reads_with_menu)

    assert (follow_chain(host, state).action is not None) is goes_on
    assert host.reader.waited <= LONGEST_MENU_FADE_IN_SECONDS + 0.02


@pytest.mark.parametrize(("line", "goes_on"), [('type #2 "5"', True), ("press #1", False), ('type #7 "5"', False)])
def test_a_line_planned_on_the_menu_may_name_a_control_of_the_screen_behind_it(line: str, goes_on: bool) -> None:
    lines = iter(parse(f"press #1\n{line}"))
    reply = Reply(1, MENU, behind_menu(Reply(0, FORM), MENU))
    state = ChainState(action=next(lines), plan=lines, progress=None, picture=None, pictures=None, snapshot=MENU,
                       reply=reply, heard=None, pressed=None, ran=1, chain_limit=12, is_browser=True,
                       result=Result(DONE, "press"), report=Report("en", "fill it"), history=[], cloud=True, started=0.0)

    assert (follow_chain(Host(0), state).action is not None) is goes_on


def test_the_screen_behind_a_menu_is_kept_while_another_menu_opens() -> None:
    first = Reply(1, MENU, behind_menu(Reply(0, FORM), MENU))

    assert behind_menu(first, MENU) is FORM and behind_menu(first, FORM) is None and behind_menu(None, MENU) is None
