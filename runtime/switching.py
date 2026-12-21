from __future__ import annotations

from collections.abc import Sequence
from itertools import takewhile

from .longtask import MAX_REPEATS
from .result import DONE

ALREADY_SEEN = ("The last {n} actions only went between apps you had already opened, and nothing changed there. "
                "Do the step still missing in the app where it goes, or reply done if none is.")
OPENING = "open_app "


def already_seen(actions: Sequence[dict[str, object]]) -> str:
    """What to tell a planner that keeps going back to the same apps only to look at them, or an empty string."""
    opened = [str(action["line"]) for action in takewhile(_is_opening, reversed(actions))]
    is_going_back = len(opened) >= MAX_REPEATS and len(set(opened)) < len(opened)

    return ALREADY_SEEN.format(n=len(opened)) if is_going_back else ""


def _is_opening(action: dict[str, object]) -> bool:
    return action.get("status") == DONE and str(action.get("line")).startswith(OPENING)
