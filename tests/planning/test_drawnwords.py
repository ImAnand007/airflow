from __future__ import annotations

from dataclasses import replace

import pytest

from runtime import cellbox, drawnwords
from runtime.request import user_message
from runtime.snapshot import Element, Snapshot
from tests.support.drawnpages import KEYS_ONLY, PICTURE, REDO, UNDO, drawn_document, drawn_sheet, page

ERASE = "delete the phrase See you there"
FOUND = ['key cmd+f   -> brought up: textfield "Find in document"', 'type "See you there"', "key escape"]
NOTES = Element(8, "AXTextArea", "textarea", "Speaker notes", value="Click to add notes", in_web=True)


@pytest.mark.parametrize(("code", "request_text"), [
    ("en", ERASE), ("en", "replace Friday with Monday"), ("en", "make the word Friday bold"), ("en", "make the title bold"),
    ("es", "borrá la frase Cada uno paga su parte"), ("es", "cambiá viernes por sábado"),
    ("es", "poné en cursiva la línea Hotel en el centro"), ("es", "convertí Presupuesto total en un título")])
def test_a_planner_that_changes_drawn_words_is_told_to_select_them_with_the_find(code: str, request_text: str) -> None:
    told = user_message(code, request_text, drawn_document(PICTURE), [])

    assert told.endswith(drawnwords.SELECT_BY_FIND) and "key cmd+f" in told and "key escape" in told


@pytest.mark.parametrize("screen", [drawn_document(NOTES, PICTURE), page(KEYS_ONLY, PICTURE)])
def test_one_word_of_a_box_or_of_a_page_that_is_no_text_document_is_selected_by_its_point(screen: Snapshot) -> None:
    told = drawnwords.hint(screen, "make the word Friday bold", "en")

    assert told == drawnwords.SELECT_BY_PLACE.format(field=7, drawing=9)


@pytest.mark.parametrize("screen", [
    None, drawn_document(), page(UNDO, REDO, replace(KEYS_ONLY, value="See you there"), PICTURE), page(KEYS_ONLY, PICTURE)])
def test_nothing_is_said_where_the_words_can_be_read_or_no_picture_shows_them(screen: Snapshot | None) -> None:
    assert drawnwords.hint(screen, ERASE, "en") == ""


@pytest.mark.parametrize("request_text", ["turn on bold", "delete this image", "delete it", "add a line at the end", ""])
def test_nothing_is_said_when_no_written_words_are_to_be_changed(request_text: str) -> None:
    assert drawnwords.hint(drawn_document(PICTURE), request_text, "en") == ""


@pytest.mark.parametrize("address", ["1:1", "A2:C2", "B2:B5", "B:B", "prices"])
@pytest.mark.parametrize("request_text", ["poné en negrita la primera fila", "borrá los precios", "cambiá yerba por mate",
                                          "poné en negrita la palabra yerba"])
def test_a_spreadsheet_with_more_than_one_cell_selected_is_told_nothing_of_drawn_words(address: str, request_text: str) -> None:
    bold = Element(12, "AXCheckBox", "checkbox", "Negrita (⌘B)", in_web=True)
    told = user_message("es", request_text, drawn_sheet(address, bold, PICTURE), [])

    assert "only drawn" not in told and "select_text cannot" not in told


def test_a_spreadsheet_with_one_cell_selected_is_told_about_its_cells() -> None:
    told = user_message("en", ERASE, drawn_sheet("B5", PICTURE), [])

    assert cellbox.REACH_BY_ADDRESS.format(id=4, next=cellbox.SELECT_FIRST) in told and "select_text cannot" not in told


@pytest.mark.parametrize(("history", "change"), [
    ([*FOUND, "key delete"], "key delete"), ([*FOUND, 'type "Bye"   -> the focused field now holds ""', "key escape"], 'type "Bye"'),
    ([*FOUND, "key cmd+b", "look   -> a picture is attached to this turn"], "key cmd+b"),
    ([*FOUND, 'press #50 (checkbox "Bold (⌘B)")   -> now on'], 'press #50 (checkbox "Bold (⌘B)")'),
    (["press #9 40 20", "key shift+end", 'key delete   -> brought up: button "Saving"'], "key delete"),
    ([*FOUND, "key delete", *FOUND], "key delete"), ([*FOUND, "key delete", *FOUND, "key cmd+b", "key cmd+z"], "key delete")])
def test_a_change_that_ran_is_compared_with_the_picture_before_anything_else(history: list[str], change: str) -> None:
    told = drawnwords.hint(drawn_document(PICTURE), ERASE, "en", history)

    assert told == drawnwords.COMPARE_FIRST.format(step=change)


def test_the_words_that_are_left_after_a_change_are_still_found_by_the_document() -> None:
    request_text = "delete the phrase See you there and the phrase Bring a coat"
    told = drawnwords.hint(drawn_document(PICTURE), request_text, "en", [*FOUND, "key delete"])

    assert "do only what is missing" in told and "key cmd+f" in told


@pytest.mark.parametrize("history", [
    [], ["key escape", "press #9 40 20"], FOUND, [*FOUND, "key escape", *FOUND], [*FOUND, "press #9 40 20"],
    [*FOUND, "key shift+end"], [*FOUND, "key delete", "key cmd+z"], ["key cmd+f", 'type "See"', "key delete", 'type "you"'],
    [*FOUND, "key delete   -> stale: the selection changed before the key"],
    [*FOUND, "key delete   -> failed: a dialog is open"], [*FOUND, "key delete   -> not run: the reply was longer"]])
def test_a_click_a_selection_or_what_was_taken_back_is_no_change(history: list[str]) -> None:
    assert drawnwords.hint(drawn_document(PICTURE), ERASE, "en", history) == drawnwords.SELECT_BY_FIND


@pytest.mark.parametrize(("code", "request_text", "is_told"), [
    ("es", "poné el título en negrita", True), ("es", "cambiá el título por Nuestra misión", True),
    ("en", "make the title bold", True), ("en", "delete this image", False), ("es", "agregá una diapositiva", False)])
def test_the_words_of_one_box_are_selected_from_inside_it(code: str, request_text: str, is_told: bool) -> None:
    told = user_message(code, request_text, drawn_document(NOTES, PICTURE), [])

    assert (drawnwords.SELECT_IN_A_BOX.format(drawing=9) in told) is is_told
