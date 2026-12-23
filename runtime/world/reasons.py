from __future__ import annotations

from ..actions import Action
from ..snapshot import Snapshot
from .controls import is_shown

ANOTHER_APP = "another app is in front"
ALREADY_ON = "it was already on when it came up, and pressing it turns it off: press it only for that"


def find_obstacle(step: Action, screen: Snapshot, *, is_app_in_front: bool) -> str:
    """Why a step could not run on the last read, without quoting what was on the screen."""
    if not is_app_in_front:
        return ANOTHER_APP

    over = f"; a {screen.dialog} is open" if screen.dialog else ""
    if screen.context_menu and step.kind == "menuitem" and not is_shown(step, screen):
        return "no item of the open menu has that name: choose one of those it lists now, by its number"
    if not step.kind:
        return f"no editable field has the keyboard{over}"
    if is_shown(step, screen):
        return f"its control is disabled, repeated or without the keyboard{over}"

    return f"its control is not on the screen{over}"
