from __future__ import annotations

from ..actions import TREE_CHANGING

COUNTER_CHANGED = "The counter changed."
NO_EFFECT = "Nothing changed on the screen. Check for a rejection or a pending operation before continuing."
CHANGED_ELSEWHERE = ("Nothing changed at that point, but something else in the window did. If that is what the step "
                     "brings about, go on with the next one.")
ALREADY_IN_FRONT = "The app or page the line opened is already in front."
UNKNOWN = "The result is not visible. Do not repeat an action whose effect is uncertain."
REJECTED = "The input was rejected. Check the current screen before trying a different action."
ANSWER_SIGHT_HINT = "Read the screen or look at it before answering from it."
STUCK = "the task stopped because it repeated actions without progress"
UNVERIFIED = "the requested result could not be verified"
GOAL_PENDING = "Not finished: the screen does not show \"{target}\" yet. Send the next action that leads to it."
UNOBSERVABLE = "the requested goal is not visible on this screen"
WINDOW_CHANGED = "The window or dialog changed."
TITLE_CHANGED = "The window title changed. Inspect the latest window."
TEXT_CHANGED = "Visible text changed. Check the latest text for the result or a rejection."
MENUS_CHANGED = "A menu item changed state. Inspect the latest controls."
NUMBERS_CHANGED = "A slider or stepper changed. Check its new value before continuing."
CONTROLS_CHANGED = "Controls or their state changed. Inspect the latest controls."
DRAWING_CHANGED = "The drawing changed. Inspect the new picture before continuing."
DOCUMENT_APPEARED = "A new document window appeared."
CHANGES = frozenset((WINDOW_CHANGED, TITLE_CHANGED, TEXT_CHANGED, MENUS_CHANGED,
                     NUMBERS_CHANGED, CONTROLS_CHANGED, DRAWING_CHANGED, DOCUMENT_APPEARED))
CHANGES_SCREEN = frozenset((*TREE_CHANGING, "type", "focus"))
