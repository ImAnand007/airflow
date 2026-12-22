from __future__ import annotations

import re
from collections.abc import Sequence

from .actions import VERBS
from .clicktrail import PICTURE_NOTE
from .result import FAILED, STALE

DRAG_BETWEEN_POINTS = re.compile(rf"drag #\d+ \d+ \d+ \d+ \d+(?!.*   -> (?:{FAILED}|{STALE}): )")
COMPARE_FIRST = (
    "The last line dragged something in the picture. Compare first: if what was asked for is where it should be, reply "
    "done. If it became bigger or smaller instead of moving, the drag took one of its handles: reply only key cmd+z, and "
    "next drag it by its outline, far from every handle.")


def hint(history: Sequence[str], notes: Sequence[str] | None) -> str:
    """What to check in a new picture when the last action was a drag between two points, or an empty text."""
    if not notes or not notes[-1].startswith(PICTURE_NOTE):
        return ""

    last = next((entry for entry in reversed(history) if entry.partition(" ")[0] in VERBS), "")
    return COMPARE_FIRST if DRAG_BETWEEN_POINTS.match(last) else ""
