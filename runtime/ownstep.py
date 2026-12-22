from __future__ import annotations

from . import strictness
from .actions import Action
from .clipboard_shortcuts import normalized_keys

POINT_VERBS = frozenset({"press", "open", "menu", "drag"})
TEXT_VERBS = frozenset({"type", "paste"})
STEADY_KEYS = frozenset({"escape", "enter", "tab", "delete"})     # the others may scroll the place of a point away


def are_clicks_on_points(*steps: Action | None) -> bool:
    """Whether every step is a click on a point of a picture."""
    return all(step is not None and step.verb == "press" and step.start is not None for step in steps)


def can_redraw_place(last: Action | None, action: Action) -> bool:
    """Whether the line of the same reply that ran just before can be what redrew the point of this one."""
    if strictness.is_strict() or are_clicks_on_points(last, action):
        return are_clicks_on_points(last, action)
    if last is None or action.start is None or action.verb not in POINT_VERBS:
        return False

    is_steady_key = last.verb == "key" and normalized_keys(last.text or "") in STEADY_KEYS
    return are_clicks_on_points(last) or last.verb in TEXT_VERBS or is_steady_key
