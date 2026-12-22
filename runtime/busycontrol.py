from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .longtask import signature
from .progress.stagnation import calm
from .snapshot import Element, Snapshot

POLL_SECONDS = 0.25
Handles = tuple[object, ...]


@dataclass(frozen=True)
class BusyWait:
    read: Callable[[], Snapshot]
    pump: Callable[[float], None]
    stopped: Callable[[], bool]
    clock: Callable[[], float]
    longest_s: float

    def until_enabled(self, snapshot: Snapshot, pressed: object, stayed_disabled: Handles) -> tuple[Snapshot, Handles]:
        """Read again while a just-pressed control is shown disabled.

        Args:
            snapshot: The read that followed the press.
            pressed: The handle of the pressed control.
            stayed_disabled: The controls that had their whole wait before and never came back.

        Returns:
            The last read, and the controls that never came back with this one when it did not either.
        """
        deadline = self.clock() + self.longest_s
        others = tuple(handle for handle in stayed_disabled if handle != pressed)
        while (busy := _shown_disabled(snapshot, pressed)) and not self.stopped():
            if self.clock() >= deadline:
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


def _is_alike(one: Element, other: Element) -> bool:
    if not one.frame or not other.frame or one.kind != other.kind:
        return False

    return one.frame[3] == other.frame[3]
