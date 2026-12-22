from __future__ import annotations

import pytest

from runtime.actions import parse, parse_line
from runtime.controlaction import as_meant
from runtime.revision import Reply
from runtime.snapshot import Element, Snapshot

SCREEN = Snapshot({"pid": 1}, "Letter", [
    Element(1, "AXMenuItem", "menu", "File > Export as PDF…"), Element(2, "AXMenuItem", "menuitem", "Rename"),
    Element(3, "AXRow", "row", "report.txt"), Element(4, "AXMenuButton", "menubutton", "Action")])


@pytest.mark.parametrize(("line", "meant"), [
    ("menu #1", "press #1"), ("menu #2", "press #2"), ('menu menu "File > Print"', 'press menu "File > Print"'),
    ("menu #3", "menu #3"), ("menu #4", "menu #4"), ("press #1", "press #1"), ("menu #9", "menu #9")])
def test_a_menu_asked_of_an_item_of_a_menu_is_a_press_of_it(line: str, meant: str) -> None:
    assert as_meant(parse_line(line), SCREEN).line() == meant


def test_a_reply_is_taken_as_it_is_meant() -> None:
    reply = Reply(0, SCREEN)

    assert [action.line() for action in reply.once(parse("menu #1\nmenu #3"))] == ["press #1", "menu #3"]
