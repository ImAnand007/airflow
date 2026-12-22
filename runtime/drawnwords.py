from __future__ import annotations

from .controlaction import is_editable_text
from .snapshot import Element, Snapshot
from .surface import SURFACE_KIND
from .textformat import names_one_word

# Measured on a document drawn by its page (22 Dec 2026): without this 3 replies in 4 formatted the whole line, and with it
# 4 in 4 selected just the word. A whole line is selected well with no advice, 5 in 5, and advice on both made the planner
# take the line for the word.
SELECT_BY_PLACE = (
    "The field #{field} holds none of the words of this document: they are only drawn, and select_text cannot select "
    "them. Select them where the picture shows them: open #{drawing} x y selects the one word at that point, and then "
    "each key alt+shift+right adds the next word.")


def hint(snapshot: Snapshot | None, request: str, code: str) -> str:
    """How to select the word a format is for when the field with the keyboard does not hold it, or an empty text."""
    if snapshot is None or not names_one_word(request, code):
        return ""

    field = next((element for element in snapshot.elements if element.focused and is_editable_text(element)), None)
    drawing = next((element for element in snapshot.elements if element.kind == SURFACE_KIND), None)
    if field is None or drawing is None or _shows_a_word(field):
        return ""

    return SELECT_BY_PLACE.format(field=field.id, drawing=drawing.id)


def _shows_a_word(field: Element) -> bool:
    """Whether a field holds more than the invisible characters a page keeps in the one that only takes its keys."""
    return field.secure or any(character.isprintable() and not character.isspace() for character in field.value)
