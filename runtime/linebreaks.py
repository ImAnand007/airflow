from __future__ import annotations

from dataclasses import replace

from . import strictness
from .actions import Action
from .safety import classify
from .snapshot import Element, Snapshot

MOVING_CHARACTERS = frozenset("\n\t")
TABLE_KINDS = frozenset({"cell", "row", "table", "grid"})
NOT_TYPED = ('Enter would do more than break a line there, so nothing was typed: take the text with copy "the text", '
             "then paste it")


def refusal(text: str, element: Element | None, snapshot: Snapshot | None) -> str:
    """Why a text with line breaks or tabs is not typed: they are pressed, and Enter there is a risk of its own."""
    if not MOVING_CHARACTERS & set(text) or is_in_a_table(element, snapshot):
        return ""

    return NOT_TYPED if classify(Action("key", text="enter"), _with_the_keyboard_in(element, snapshot)) else ""


def with_its_last_cell_closed(text: str, element: Element | None, snapshot: Snapshot | None) -> str:
    """The text of several cells ending in Enter, without which the last one stays open and keeps nothing."""
    is_open = bool(MOVING_CHARACTERS & set(text)) and not text.endswith("\n")

    return text + "\n" if is_open and is_in_a_table(element, snapshot) else text


def is_in_a_table(element: Element | None, snapshot: Snapshot | None) -> bool:
    """Whether the keys reach a cell or its table, where Enter and Tab go to another cell."""
    focused = next((other for other in snapshot.elements if other.focused), None) if snapshot is not None else None
    reached = element or focused

    return not strictness.is_strict() and reached is not None and reached.kind in TABLE_KINDS


def _with_the_keyboard_in(element: Element | None, snapshot: Snapshot | None) -> Snapshot | None:
    if element is None or snapshot is None:
        return snapshot
    others = [replace(other, focused=False) for other in snapshot.elements if other.id != element.id]

    return replace(snapshot, elements=[*others, replace(element, focused=True)])
