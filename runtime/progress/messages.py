from __future__ import annotations

from ..actions import TREE_CHANGING

COUNTER_CHANGED = "The counter changed."
NO_EFFECT = "Nothing changed on the screen. Check for a rejection or a pending operation before continuing."
ALREADY_IN_FRONT = "The app or page the line opened is already in front."
UNKNOWN = "The result is not visible. Do not repeat an action whose effect is uncertain."
REJECTED = "The input was rejected. Check the current screen before trying a different action."
STUCK = "the task stopped because it repeated actions without progress"
UNVERIFIED = "the requested result could not be verified"
GOAL_PENDING = "Not finished: the screen does not show \"{target}\" yet. Send the next action that leads to it."
UNOBSERVABLE = "the requested goal is not visible on this screen"
CHANGES_SCREEN = frozenset((*TREE_CHANGING, "type", "focus"))
