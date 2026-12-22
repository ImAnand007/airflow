from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.drawndocument import is_an_editor, is_drawn_document, is_drawn_work
from runtime.snapshot import Element, Snapshot
from tests.support.drawnpages import KEYS_ONLY, REDO, UNDO, drawn_document, drawn_sheet, page

SEND = Element(10, "AXButton", "button", "Send", in_web=True, handle="send")
SHARE = Element(11, "AXButton", "button", "Share", focused=True, in_web=True)


@pytest.mark.parametrize("value", ["", "\u200b\u200b", "\ufeff\n"])
def test_a_named_area_with_no_word_in_a_page_with_its_own_undo_hears_the_keys_of_a_drawn_document(value: str) -> None:
    area = replace(KEYS_ONLY, value=value)

    assert is_drawn_document(page(UNDO, REDO, area))
    assert is_drawn_document(page(UNDO, REDO, replace(area, focused=False)))


@pytest.mark.parametrize("label", ["Message", "Ask anything", "Add a comment", "Source text"])
def test_an_empty_box_of_an_ordinary_page_is_not_a_drawn_document(label: str) -> None:
    assert not is_drawn_document(page(SHARE, replace(KEYS_ONLY, label=label, value="")))
    assert not is_drawn_document(page(replace(KEYS_ONLY, label=label, value="")))


@pytest.mark.parametrize("elements", [
    [], [UNDO, REDO], [UNDO, KEYS_ONLY], [UNDO, REDO, replace(KEYS_ONLY, value="See you there")],
    [UNDO, REDO, SHARE, replace(KEYS_ONLY, focused=False)], [UNDO, REDO, replace(KEYS_ONLY, in_web=False)],
    [UNDO, REDO, replace(KEYS_ONLY, secure=True)], [UNDO, REDO, replace(KEYS_ONLY, label="Message")],
    [UNDO, REDO, KEYS_ONLY, SEND], [replace(UNDO, in_web=False), replace(REDO, in_web=False), KEYS_ONLY]])
def test_words_that_can_be_read_a_message_and_a_page_with_no_undo_are_no_drawn_document(elements: list[Element]) -> None:
    assert not is_drawn_document(page(*elements))


@pytest.mark.parametrize("address", ["B5", "1:1", "A2:C2", "B:B", "1:1048576", "prices"])
def test_a_sheet_is_no_document_whatever_its_box_says_is_selected(address: str) -> None:
    named = Element(8, "AXTextArea", "textarea", "Sheet content", focused=True, in_web=True)

    assert not is_drawn_document(drawn_sheet(address))
    assert address == "prices" or not is_drawn_document(drawn_document(*drawn_sheet(address).elements[3:4], named))


@pytest.mark.parametrize(("screen", "is_editor"), [
    (drawn_document(), True), (drawn_sheet("B5"), True), (page(UNDO), False), (page(SHARE), False),
    (page(replace(UNDO, label="Undo"), replace(REDO, label="Redo")), True), (page(replace(UNDO, label="Do not undo"), REDO), False)])
def test_an_editor_is_a_page_that_offers_its_own_undo_and_redo(screen: Snapshot, is_editor: bool) -> None:
    assert is_an_editor(screen) is is_editor


DRAWING = Element(3, "AXImage", "canvas", "drawing surface 900 wide 600 high", in_web=True)
SEEN = Element(12, "AXWindow", "canvas", "the whole window 900 wide 600 high", seen=True)


@pytest.mark.parametrize(("screen", "is_drawn"), [
    (drawn_document(), True), (drawn_sheet("B5"), True), (drawn_sheet("1:1"), True), (page(UNDO, REDO, DRAWING, SHARE), True),
    (page(DRAWING, SHARE), False), (page(UNDO, REDO, SEEN, SHARE), False), (page(KEYS_ONLY), False),
    (page(UNDO, REDO, replace(KEYS_ONLY, value="See you there")), False), (page(), False)])
def test_the_work_is_drawn_in_an_editor_that_lists_no_name_or_word_of_it(screen: Snapshot, is_drawn: bool) -> None:
    assert is_drawn_work(screen) is is_drawn
