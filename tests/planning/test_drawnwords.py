from __future__ import annotations

import pytest

from runtime import cellbox, drawnwords
from runtime.request import user_message
from runtime.snapshot import Element, Snapshot

ONE_WORD = "make the word Friday bold"


def document(value: str = "\u200b\u200b", *, focused: bool = True, secure: bool = False,
             is_pictured: bool = True) -> Snapshot:
    field = Element(7, "AXTextArea", "textarea", "Document content", value=value, focused=focused, secure=secure, handle="text")
    picture = [Element(9, "AXWindow", "canvas", "the whole window 900 wide 600 high")] if is_pictured else []

    return Snapshot(app={"name": "Browser", "pid": 3}, window="Letter", elements=[field, *picture])


@pytest.mark.parametrize(("code", "request_text"), [("en", ONE_WORD), ("es", "poné en negrita la palabra viernes")])
@pytest.mark.parametrize("value", ["", "\u200b\u200b", "\ufeff\n"])
def test_a_planner_that_formats_a_drawn_word_is_told_how_to_select_it(code: str, request_text: str, value: str) -> None:
    told = user_message(code, request_text, document(value), [])

    assert told.endswith(drawnwords.SELECT_BY_PLACE.format(field=7, drawing=9)) and "open #9 x y" in told


@pytest.mark.parametrize("screen", [
    None, document("See you on Friday"), document(focused=False), document(secure=True), document(is_pictured=False)])
def test_nothing_is_said_where_the_word_can_be_selected_or_not_pointed_at(screen: Snapshot | None) -> None:
    assert drawnwords.hint(screen, ONE_WORD, "en") == ""


@pytest.mark.parametrize("request_text", ["make the title bold", "turn on bold", "delete the word Friday", ""])
def test_nothing_is_said_when_no_single_word_is_to_be_formatted(request_text: str) -> None:
    assert drawnwords.hint(document(), request_text, "en") == ""


def test_a_spreadsheet_is_told_about_its_cells_instead() -> None:
    sheet = document()
    sheet.elements.append(Element(12, "AXTextField", "textfield", "", value="B5", handle="box"))

    told = user_message("en", ONE_WORD, sheet, [])

    assert cellbox.REACH_BY_ADDRESS.format(id=12, next=cellbox.SELECT_FIRST) in told and "select_text cannot" not in told
