from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from .controls import STATE_WORDS
from .snapshot import Element, Snapshot, quote_field

KINDS = frozenset({"checkbox", "switch", "radio", "popup", "combobox", "textfield", "textarea", "datefield",
                   "slider", "stepper"})
MOST_TOLD = 12
MOST_VALUE_CHARACTERS = 60
NOTE = ("Changed during this task and not on the screen now, as last seen: {controls}. "
        "They were left like that: do not go back only to check them.")

Key = tuple[str, str, str]
State = tuple[bool, str]


@dataclass
class LeftSet:
    """What the controls of earlier places were left holding, for a planner that no longer sees them."""

    _first: dict[Key, State] = field(default_factory=dict)
    _last: dict[Key, State] = field(default_factory=dict)
    _shown: frozenset[Key] = frozenset()

    def see(self, snapshot: Snapshot) -> None:
        """Take in a read: a control is known by its app, kind and name, and one of several alike is left out."""
        if snapshot.context_menu or snapshot.scope or snapshot.dialog:
            return

        app = str((snapshot.app or {}).get("bundle_id") or "")
        held = [((app, element.kind, element.label), element) for element in snapshot.elements if _holds_state(element)]
        count = Counter(key for key, _ in held)
        self._shown = frozenset(count)
        for key, element in held:
            if count[key] > 1:
                continue
            state = (element.selected, element.value)
            self._first.setdefault(key, state)
            self._last.pop(key, None)      # the one that changed last is told last
            self._last[key] = state

    def notes(self) -> list[str]:
        """The one line that tells them, or nothing while everything that changed is in view."""
        hidden = [_said(key, state) for key, state in self._last.items()
                  if key not in self._shown and state != self._first[key] and (key[1] != "radio" or state[0])]

        return [NOTE.format(controls="; ".join(hidden[-MOST_TOLD:]))] if hidden else []


def _holds_state(element: Element) -> bool:
    return element.kind in KINDS and bool(element.label) and not (element.secure or element.seen)


def _said(key: Key, state: State) -> str:
    _, kind, label = key
    is_on, value = state
    if kind in STATE_WORDS:
        return f'{kind} "{quote_field(label)}" {STATE_WORDS[kind] if is_on else "off"}'

    return f'{kind} "{quote_field(label)}" = "{quote_field(value, MOST_VALUE_CHARACTERS)}"'
