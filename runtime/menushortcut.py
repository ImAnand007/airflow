from __future__ import annotations

from .actions import Action
from .clipboard_shortcuts import normalized_keys
from .result import Result
from .snapshot import Snapshot

DISABLED = 'its command is disabled here, go where it applies: "{name}"'


def note_disabled(result: Result, action: Action, snapshot: Snapshot | None) -> None:
    """Tell in the result of a key combo that the app offers its command nowhere on the screen it was sent to."""
    if not result.ok or action.verb != "key" or snapshot is None:
        return

    wanted = normalized_keys(action.text or "")
    items = [element for element in snapshot.elements
             if element.kind == "menu" and element.shortcut and normalized_keys(element.shortcut) == wanted]
    if items and not any(item.enabled for item in items):
        said = DISABLED.format(name=items[0].label)
        result.detail = f"{result.detail}; {said}" if result.detail else said
