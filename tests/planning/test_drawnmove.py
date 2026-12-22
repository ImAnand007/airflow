from __future__ import annotations

from dataclasses import replace

import pytest

from runtime import dragresult, drawnmove
from runtime.clicktrail import PICTURE_NOTE
from runtime.request import user_message
from runtime.snapshot import Element, Snapshot
from tests.support.drawnpages import KEYS_ONLY, PICTURE, REDO, UNDO, drawn_document, drawn_sheet, page

PICTURED = ["a page", f"{PICTURE_NOTE} #9 as it is now"]
MOVE = "move the title box down"
NOTES = Element(8, "AXTextArea", "textarea", "Speaker notes", value="Click to add notes", in_web=True)
BOLD = Element(12, "AXCheckBox", "checkbox", "Negrita (⌘B)", in_web=True, handle="bold")
DRAWING = Element(3, "AXImage", "canvas", "drawing surface 1200 wide 700 high", in_web=True, handle="drawing")
SLIDE = drawn_document(NOTES, BOLD, PICTURE)


@pytest.mark.parametrize(("code", "request_text"), [
    ("es", "mové el cuadro del título más abajo"), ("es", "podés mover el cuadro de texto al centro"),
    ("es", "arrastrá el subtítulo hacia la izquierda"), ("en", MOVE), ("en", "drag the text box to the left")])
def test_a_planner_that_moves_the_selected_text_box_of_a_slide_is_told_to_take_its_outline(code: str, request_text: str) -> None:
    told = user_message(code, request_text, SLIDE, ["press #9 495 315"], notes=PICTURED)

    assert told.endswith(drawnmove.MOVE_BY_OUTLINE)


@pytest.mark.parametrize(("code", "request_text"), [
    ("es", "mové el rectángulo a la derecha"), ("es", "mové la estrella al centro"), ("es", "podés mover la imagen al centro"),
    ("es", "movelo a la carpeta de arriba"), ("es", "mové el icono de la app al costado del Dock"),
    ("es", "mové el archivo acta.txt a la carpeta de abajo"), ("es", "agregá un título abajo"), ("es", "bajá más abajo"),
    ("en", "move the circle to the left"), ("en", "drag the logo to the corner"), ("en", "move it to the top of the list"),
    ("en", "move the window left"), ("en", "add a title on top"), ("en", ""), ("xx", MOVE)])
def test_a_shape_an_image_or_a_thing_of_a_list_is_moved_as_before(code: str, request_text: str) -> None:
    assert drawnmove.hint(SLIDE, PICTURED, request_text, code) == ""


@pytest.mark.parametrize("screen", [
    None, page(DRAWING, PICTURE), page(UNDO, REDO, DRAWING, BOLD, PICTURE), drawn_document(NOTES, PICTURE),
    drawn_document(BOLD, PICTURE), drawn_document(NOTES, replace(BOLD, kind="menu"), PICTURE),
    page(UNDO, REDO, replace(KEYS_ONLY, value="See you"), NOTES, BOLD, PICTURE), drawn_sheet("A2:C2", BOLD, PICTURE)])
def test_nothing_is_said_where_a_side_may_resize_or_no_text_box_is_selected(screen: Snapshot | None) -> None:
    assert drawnmove.hint(screen, PICTURED, MOVE, "en") == ""


@pytest.mark.parametrize("notes", [None, [], ["a page"]])
def test_nothing_is_said_without_a_picture_that_shows_the_box(notes: list[str] | None) -> None:
    assert drawnmove.hint(SLIDE, notes, MOVE, "en") == ""


def test_the_turn_after_a_drag_only_compares_what_it_did_and_the_one_after_the_undo_takes_the_outline() -> None:
    dragged = "drag #9 830 284 830 484"

    after_the_drag = user_message("en", MOVE, SLIDE, [dragged], notes=PICTURED)
    after_the_undo = user_message("en", MOVE, SLIDE, [dragged, "key cmd+z"], notes=PICTURED)

    assert after_the_drag.endswith(dragresult.COMPARE_FIRST) and drawnmove.MOVE_BY_OUTLINE not in after_the_drag
    assert after_the_undo.endswith(drawnmove.MOVE_BY_OUTLINE) and dragresult.COMPARE_FIRST not in after_the_undo
