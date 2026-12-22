from __future__ import annotations

from dataclasses import replace

from .actions import Action
from .safety import classify
from .snapshot import Element, Snapshot

MOVING_CHARACTERS = frozenset("\n\t")
NOT_TYPED = ('Enter would do more than break a line there, so nothing was typed: take the text with copy "the text", '
             "then paste it")


def refusal(text: str, element: Element | None, snapshot: Snapshot | None) -> str:
    """Why a text with line breaks or tabs is not typed: they are pressed, and Enter there is a risk of its own."""
    if not MOVING_CHARACTERS & set(text):
        return ""

    return NOT_TYPED if classify(Action("key", text="enter"), _with_the_keyboard_in(element, snapshot)) else ""


def _with_the_keyboard_in(element: Element | None, snapshot: Snapshot | None) -> Snapshot | None:
    if element is None or snapshot is None:
        return snapshot
    others = [replace(other, focused=False) for other in snapshot.elements if other.id != element.id]

    return replace(snapshot, elements=[*others, replace(element, focused=True)])
