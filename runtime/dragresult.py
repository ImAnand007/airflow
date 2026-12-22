from __future__ import annotations

import re
from collections.abc import Sequence

from .actions import VERBS
from .clicktrail import has_picture
from .result import FAILED, STALE

DRAG_BETWEEN_POINTS = re.compile(rf"drag #\d+ \d+ \d+ \d+ \d+(?!.*   -> (?:{FAILED}|{STALE}): )")
COMPARE_FIRST = (
    "The last line dragged something in the picture. Compare first: if it is now as the command asks, reply done. If the "
    "command asks to change its size or to turn it, go on until it is so. If it only had to move and it became bigger or "
    "smaller or turned over instead of only moving, the drag took one of its handles: reply only key cmd+z, and next drag "
    "it by its outline, far from every handle.")


def hint(history: Sequence[str], notes: Sequence[str] | None) -> str:
    """What to check in a new picture when the last action was a drag between two points, or an empty text."""
    if not has_picture(notes):
        return ""

    last = next((entry for entry in reversed(history) if entry.partition(" ")[0] in VERBS), "")
    return COMPARE_FIRST if DRAG_BETWEEN_POINTS.match(last) else ""
