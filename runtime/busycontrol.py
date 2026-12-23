from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .longtask import signature
from .progress.stagnation import calm
from .snapshot import Element, Snapshot

POLL_SECONDS = 0.25
LEAST_OF_A_SET = 4       # a keypad or a row of letters, not the two or three buttons that answer a form
LONGEST_KEY_NAME = 3     # a seat such as 12A
Handles = tuple[object, ...]


@dataclass(frozen=True)
class Pressed:
    handle: object
    next_one: object = None     # the control that the next line of the same reply goes to


@dataclass(frozen=True)
class BusyWait:
    read: Callable[[], Snapshot]
    pump: Callable[[float], None]
    stopped: Callable[[], bool]
    clock: Callable[[], float]
    longest_s: float

    def until_enabled(self, snapshot: Snapshot, last: Pressed, stayed_disabled: Handles) -> tuple[Snapshot, Handles]:
        """Read again while a just-pressed control is shown disabled.

        Args:
            snapshot: The read that followed the press.
            last: The pressed control, and the one the next line goes to.
            stayed_disabled: The controls that were taken for used before and never came back.

        Returns:
            The last read, and the controls that never came back with this one when it did not either.
        """
        pressed, deadline = last.handle, self.clock() + self.longest_s
        others = tuple(handle for handle in stayed_disabled if handle != pressed)
        while (busy := _shown_disabled(snapshot, pressed)) and not self.stopped():
            if self.clock() >= deadline or _is_next_of_a_set(busy, snapshot, last.next_one):
                return snapshot, (*others, pressed)
            self.pump(POLL_SECONDS)
            if self.stopped():
                break
            before, snapshot = snapshot, self.read()
            if _is_one_more(busy, snapshot, others) and signature(calm(before)) == signature(calm(snapshot)):
                break

        return snapshot, others


def _shown_disabled(snapshot: Snapshot, pressed: object) -> Element | None:
    found = next((element for element in snapshot.elements
                  if element.handle is not None and element.handle == pressed), None)

    return found if found is not None and not found.enabled else None


def _is_one_more(busy: Element, snapshot: Snapshot, stayed_disabled: Handles) -> bool:
    """Whether a control like this one had its whole wait and is still disabled: used, not busy."""
    return any(not element.enabled and element.handle in stayed_disabled and _is_alike(element, busy)
               for element in snapshot.elements)


def _is_next_of_a_set(busy: Element, snapshot: Snapshot, next_one: object) -> bool:
    """Whether the next line presses another key of the same keypad, which takes it: this one is used, not busy."""
    if next_one is None or not _is_named_as_a_key(busy):
        return False

    keys = [element for element in snapshot.elements
            if _is_named_as_a_key(element) and _is_alike(element, busy) and element.frame[2] == busy.frame[2]]
    names = {element.label.strip() for element in keys}

    return len(names) >= LEAST_OF_A_SET and any(element.enabled and element.handle == next_one for element in keys)


def _is_named_as_a_key(element: Element) -> bool:
    """Whether a name is a letter, or a number with or without letters: a word says that a button does some work."""
    name = element.label.strip()

    return name.isalnum() and (len(name) == 1 or len(name) <= LONGEST_KEY_NAME and any(map(str.isdigit, name)))


def _is_alike(one: Element, other: Element) -> bool:
    if not one.frame or not other.frame or one.kind != other.kind:
        return False

    return one.frame[3] == other.frame[3]
