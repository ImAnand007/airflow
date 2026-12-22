from __future__ import annotations

from collections.abc import Sequence

from . import cellbox
from .clipboard_shortcuts import normalized_keys
from .controlaction import is_editable_text
from .drawndocument import is_all_text, is_drawn_document, shows_a_word
from .erasure import erases, steps_that_ran
from .snapshot import Element, Snapshot
from .surface import SURFACE_KIND
from .textformat import changes_words, names_one_word, sets_a_format

FIND, LEAVE_FIND, UNDO = "cmd+f", "escape", "cmd+z"
# Measured on a document drawn by its page (22 Dec 2026): without this 3 replies in 4 formatted the whole line, and with it
# 4 in 4 selected just the word. A whole line is selected well with no advice, 5 in 5, and advice on both made the planner
# take the line for the word.
SELECT_BY_PLACE = (
    "The field #{field} holds none of the words of this document: they are only drawn, and select_text cannot select "
    "them. Select them where the picture shows them: open #{drawing} x y selects the one word at that point, and then "
    "each key alt+shift+right adds the next word.")
# Measured on the recorded turns of a text document (22 Dec 2026): by a point 3 first replies in 3 erased the heading over
# the phrase, and with this 9 in 9 named the right words. In a slide its find was not tried.
SELECT_BY_FIND = (
    "The words of this document are only drawn: select_text cannot select them, and a press at a point often takes the line "
    'beside. To erase, replace or format some of them press no point: key cmd+f, type "the words exactly as the picture '
    'shows them, with their punctuation", then key escape, which leaves them selected. Then change only them: one key '
    'delete (a second one erases what is before them), type "the new text" or the format.')
# Measured on a recorded slide (22 Dec 2026): without this 12 first replies in 12 pressed the title once, and then the
# format reached every box; with it 12 in 12 opened its words.
SELECT_IN_A_BOX = (
    "The words of this document are drawn in boxes. To select all the text of one box: open #{drawing} x y on its words "
    "(a press is not enough: cmd+a would then take every box), then key cmd+a.")
COMPARE_FIRST = (
    "This task already ran {step} on words of this document. Compare the request with the picture before any other step: "
    "what is already as asked, such as words to erase that the picture does not show, is done, and doing it again spoils "
    "other words. If all of it is done, reply done. Else do only what is missing, on words the picture does show: key "
    'cmd+f, type "those words", key escape, then the change.')


def hint(snapshot: Snapshot | None, request: str, code: str, history: Sequence[str] = ()) -> str:
    """How to select the words a request changes in a document that is only drawn, or an empty text."""
    if snapshot is None:
        return ""
    if not _is_flowing_text(snapshot) and names_one_word(request, code):
        return _select_by_place(snapshot)
    if not changes_words(request, code):
        return ""
    if not _is_flowing_text(snapshot):
        return _select_in_a_box(snapshot)

    change = _last_change(steps_that_ran(history))

    return COMPARE_FIRST.format(step=change) if change else SELECT_BY_FIND


def _is_flowing_text(snapshot: Snapshot) -> bool:
    """Whether a picture shows a drawn document that is all text. A click reaches the words that are in a box."""
    return _drawing(snapshot) is not None and is_all_text(snapshot) and is_drawn_document(snapshot)


def _select_by_place(snapshot: Snapshot) -> str:
    """How to select one drawn word by its point, or an empty text for a sheet or a word that can be read."""
    field = next((element for element in snapshot.elements if element.focused and is_editable_text(element)), None)
    drawing = _drawing(snapshot)
    if field is None or drawing is None or field.secure or shows_a_word(field):
        return ""
    if not field.label or cellbox.is_in_a_sheet(snapshot):
        return ""

    return SELECT_BY_PLACE.format(field=field.id, drawing=drawing.id)


def _select_in_a_box(snapshot: Snapshot) -> str:
    """How to select all the words of one box of a drawn document, or an empty text for anything else."""
    drawing = _drawing(snapshot)
    is_pictured = drawing is not None and is_drawn_document(snapshot)

    return SELECT_IN_A_BOX.format(drawing=drawing.id) if is_pictured else ""


def _drawing(snapshot: Snapshot) -> Element | None:
    return next((element for element in snapshot.elements if element.kind == SURFACE_KIND), None)


def _last_change(steps: Sequence[str]) -> str:
    """The last step that erased, wrote or formatted words of the document and was not taken back."""
    changes: list[str] = []
    is_finding = False
    for step in steps:
        verb, _, rest = step.partition(" ")
        keys = normalized_keys(rest) if verb == "key" else ""
        is_finding = keys == FIND or is_finding and keys != LEAVE_FIND and verb != "press"

        if keys == UNDO:
            changes = changes[:-1]
        elif not is_finding and (verb in ("type", "paste") or erases(step) or sets_a_format(step)):
            changes.append(step)

    return changes[-1] if changes else ""
