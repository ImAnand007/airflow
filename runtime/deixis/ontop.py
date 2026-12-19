from __future__ import annotations

from typing import Protocol

from ..snapshot import Element, Snapshot
from .limits import ANCESTORS_CHECKED


class HitTester(Protocol):
    def element_at(self, pid: int, x: float, y: float) -> object | None:
        """The element of `pid` at a screen point (origin top-left), or None."""

    def attr_raw(self, handle: object, name: str) -> object:
        """One attribute as the platform returns it, None on any failure."""


class OnTop:
    def __init__(self, screen: HitTester):
        self.screen = screen

    def is_on_top(self, snapshot: Snapshot, element: Element, x: float, y: float) -> bool:
        """Whether what accessibility finds on top at the point is the element, something inside
        it, or something it is inside. False when it cannot tell: a frame on the screen can be
        covered by a dialog or a popover and still be in the tree."""
        pid = int(snapshot.app.get("pid") or 0)
        if not pid or element.handle is None:
            return False

        on_top = self.screen.element_at(pid, x, y)
        if on_top is None:
            return False

        return element.handle in self._ancestors(on_top) or on_top in self._ancestors(element.handle)

    def _ancestors(self, handle: object) -> list[object]:
        """The element and up to ANCESTORS_CHECKED of the elements it is inside, nearest first."""
        chain: list[object] = []
        while handle is not None and len(chain) <= ANCESTORS_CHECKED:
            chain.append(handle)
            handle = self.screen.attr_raw(handle, "AXParent")
        return chain
