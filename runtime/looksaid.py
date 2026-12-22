from __future__ import annotations

from .snapshot import Snapshot

TURNED_OFF = "looking at the screen is turned off: work with the list, or tell the user what cannot be found"
ATTACHED = "a picture is attached to this turn"
NOT_TAKEN = "the screen could not be pictured: work with the list, or tell the user what cannot be found"
MENU_IS_LISTED = "a menu is open and every one of its items is in the list: press one, or close it with key escape"


def outcome(picture: object | None, snapshot: Snapshot) -> str:
    """What a look got, as it is told to the planner."""
    if picture is not None:
        return ATTACHED

    return MENU_IS_LISTED if snapshot.context_menu else NOT_TAKEN
