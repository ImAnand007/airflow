from __future__ import annotations

from ..actions import TREE_CHANGING

COUNTER_CHANGED = "The counter changed."
NO_EFFECT = "Nothing changed on the screen. Check for a rejection or a pending operation before continuing."
ENTRY_SEPARATOR = "   -> "
NO_EFFECT_MARK = ENTRY_SEPARATOR + "done, but nothing on screen changed"
ALREADY_IN_FRONT = "The app or page the line opened is already in front."
UNKNOWN = "The result is not visible. Do not repeat an action whose effect is uncertain."
REJECTED = "The input was rejected. Check the current screen before trying a different action."
STUCK = "the task stopped because it repeated actions without progress"
UNVERIFIED = "the requested result could not be verified"
UNOBSERVABLE = "the requested goal is not visible on this screen"
CHANGES_SCREEN = frozenset((*TREE_CHANGING, "type", "focus"))
