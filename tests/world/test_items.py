from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.snapshot import Element, Snapshot
from runtime.world.controls import is_shown, named, resolve

LIST = Element(1, "AXOutline", "outline", "Files", focused=True, frame=(200, 100, 400, 300), handle="list")
CHOSEN = Element(2, "AXRow", "row", "letter.txt", selected=True, frame=(200, 120, 400, 20), handle="letter")
OTHER = Element(3, "AXRow", "row", "photo.png", frame=(200, 140, 400, 20), handle="photo")
AS_ICON = replace(CHOSEN, role="AXImage", kind="icon", frame=(220, 120, 64, 64))
PLACE = Element(4, "AXRow", "row", "Documents", selected=True, frame=(0, 100, 150, 20), handle="place")


def _screen(*elements: Element) -> Snapshot:
    return Snapshot({"pid": 1}, "Files", list(elements))


def test_an_item_of_a_list_is_found_whichever_way_the_list_is_shown() -> None:
    found = resolve(parse_line('press row "letter.txt"'), _screen(LIST, AS_ICON))

    assert found is not None and found.line() == "press #2"
    assert is_shown(parse_line('press row "letter.txt"'), _screen(LIST, AS_ICON))


def test_a_row_comes_before_an_icon_of_the_same_name() -> None:
    found = resolve(parse_line('press row "letter.txt"'), _screen(LIST, CHOSEN, replace(AS_ICON, id=5)))

    assert found is not None and found.line() == "press #2"


def test_a_key_on_the_chosen_item_of_a_list_is_kept_with_the_item() -> None:
    cell = replace(CHOSEN, id=5, role="AXCell", kind="cell")
    key = named(parse_line("key enter"), _screen(LIST, CHOSEN, OTHER, PLACE, cell))

    assert key is not None and key.line() == 'key enter on row "letter.txt"'


@pytest.mark.parametrize(("elements", "is_sent"), [
    ((LIST, CHOSEN), True), ((LIST, AS_ICON), True), ((LIST, replace(CHOSEN, selected=False)), False),
    ((replace(LIST, focused=False), CHOSEN), False), ((LIST, replace(CHOSEN, frame=PLACE.frame)), False)])
def test_a_key_goes_to_an_item_only_while_it_is_chosen_in_the_list_with_the_keyboard(
        elements: tuple[Element, ...], is_sent: bool) -> None:
    found = resolve(parse_line('key enter on row "letter.txt"'), _screen(*elements))

    assert (found.line() if found else None) == ("key enter" if is_sent else None)
