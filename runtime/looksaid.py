from __future__ import annotations

from .snapshot import Snapshot

TURNED_OFF = "looking at the screen is turned off: work with the list, or tell the user what cannot be found"
ALL_TAKEN = "no more pictures can be taken in this task: work with the list and what the earlier ones showed"
ATTACHED = "a picture is attached to this turn"
ENLARGED = "a picture is attached to this turn, with the part you asked for larger under it"
NOT_TAKEN = "the screen could not be pictured: work with the list, or tell the user what cannot be found"
MENU_IS_LISTED = "a menu is open and every one of its items is in the list: press one, or close it with key escape"


def refusal(may_show: bool) -> str:
    """Why a look is not carried out: the person turned looking off, or this task took all its pictures."""
    return ALL_TAKEN if may_show else TURNED_OFF


def outcome(picture: object | None, snapshot: Snapshot) -> str:
    """What a look got, as it is told to the planner."""
    if picture is not None:
        return ENLARGED if getattr(picture, "closer", None) is not None else ATTACHED

    return MENU_IS_LISTED if snapshot.context_menu else NOT_TAKEN
