from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from .. import clicktrail, vision
from ..moving import telling as moving

if TYPE_CHECKING:
    from ..snapshot import Snapshot
    from .piece import Piece

ENLARGED = ("Right under the window is its part from {left} {top} to {right} {bottom}, {times} times larger. The red numbers "
            "on it count the same points as those of the window, so act on a place in it with the numbers there.")
NOT_SHOWN = "The part you asked to look at closer is not in this picture, or shows no more when it is larger."
HOW = ("When small or drawn detail decides the next step and cannot be read in the picture, send look #N x1 y1 x2 y2 with "
       "the two corners of that part: the next picture has it larger too. Else do not look again.")


def note(piece: Piece | None) -> str:
    """What the planner is told of a part it asked to look at closer."""
    if piece is None:
        return NOT_SHOWN

    left, top, width, height = piece.part

    return ENLARGED.format(left=left, top=top, right=left + width, bottom=top + height, times=f"{piece.scale:.1f}")


def hint(snapshot: Snapshot | None, notes: Sequence[str] | None, *, is_drawn: bool) -> str:
    """How to look closer, on a turn whose picture says what no list does; an empty text for any other.

    Args:
        snapshot: The screen of the turn.
        notes: The notes of the turn, the one of its picture last.
        is_drawn: Whether the picture is of a drawn surface.
    """
    if snapshot is None or not clicktrail.has_picture(notes) or moving.is_told(notes):
        return ""

    return HOW if is_drawn or vision.needed(snapshot) else ""
