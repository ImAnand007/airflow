from __future__ import annotations

from collections.abc import Sequence

from . import clicktrail
from .drawndocument import is_all_text, is_drawn_document
from .snapshot import Snapshot
from .textformat import is_format_control
from .world.phrasing import phrases, spoken

WORDS = "text_box_moves"
# Measured on two recorded turns of a slide with its title box selected (22 Dec 2026): without this 7 first replies in 7
# started inside the box, and with it 4 in 4 started within 5 points of its outline and away from every handle.
MOVE_BY_OUTLINE = (
    "A selected text box is moved only by the line of its outline: a drag that starts inside it, even just under the line, "
    "selects its text. Start the drag exactly on its top line: the y of its two top corners, read to the point (413, not 410 "
    "or 420), and an x a quarter of the way from the left one to the right one, never the middle. The handles, on the corners and in the middle of every side, "
    "resize it, and the round one outside turns it.")


def hint(snapshot: Snapshot | None, notes: Sequence[str] | None, request: str, code: str) -> str:
    """Where to take the selected text box of a drawn document when the request is to move it, or an empty text."""
    if snapshot is None or not clicktrail.has_picture(notes) or not _moves_a_text_box(request, code):
        return ""

    return MOVE_BY_OUTLINE if _has_a_box_selected(snapshot) else ""


def _moves_a_text_box(request: str, code: str) -> bool:
    """Whether a request says that a text box moves and where to: "move the title box down"."""
    said = tuple(word.folded for word in spoken(request))

    return all(phrases(code, WORDS, name).occurs_in(said) for name in ("verbs", "boxes", "places"))


def _has_a_box_selected(snapshot: Snapshot) -> bool:
    """Whether a drawn document that holds its text in boxes offers the formats of a text, as it does for a selected one."""
    is_formatting = any(is_format_control(element) for element in snapshot.elements)

    return is_formatting and is_drawn_document(snapshot) and not is_all_text(snapshot)
