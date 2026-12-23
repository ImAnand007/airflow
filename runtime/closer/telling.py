from __future__ import annotations

import re
from collections.abc import Sequence
from typing import TYPE_CHECKING

from .. import clicktrail
from ..moving import telling as moving
from ..progress.messages import NO_EFFECT

if TYPE_CHECKING:
    from .piece import Piece

ENLARGED = ("Right under the window is its part from {left} {top} to {right} {bottom}, {times} times larger. The red "
            "numbers on it count the same points as those of the window, so act on a place in it with them.")
NOT_SHOWN = "The part you asked to look at closer is not in this picture, or shows no more when it is larger."
HOW = ("The last click on a point changed nothing. If what is there is too small to tell, look closer before you click "
       "again: look #N x1 y1 x2 y2, with two corners around it, has that part larger in the next picture, with its red "
       "numbers.")
POINT_CLICK = re.compile(r"^(?:press|open|menu) #\d+ \d+ \d+")


def note(piece: Piece | None) -> str:
    """What the planner is told of a part it asked to look at closer."""
    if piece is None:
        return NOT_SHOWN

    left, top, width, height = piece.part

    return ENLARGED.format(left=left, top=top, right=left + width, bottom=top + height, times=f"{piece.scale:.1f}")


def hint(notes: Sequence[str] | None, history: Sequence[str]) -> str:
    """How to look closer, on the turn after a click on a point that came to nothing; an empty text for any other.

    Args:
        notes: The notes of the turn, the one of its picture last.
        history: What was done and what came of it, one line each.
    """
    if not clicktrail.has_picture(notes) or moving.is_told(notes) or not history or history[-1] != NO_EFFECT:
        return ""

    return HOW if any(POINT_CLICK.match(line) for line in history[-2:-1]) else ""
