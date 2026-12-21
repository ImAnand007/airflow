from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .background.verify import at_edge, page_position
from .backgroundedit import Accessibility

SCROLL_AREA = "AXScrollArea"
PAGE_ACTIONS = {"down": "AXScrollDownByPage", "up": "AXScrollUpByPage"}
MAX_LEVELS = 6                               # from a list to the area it scrolls in


@dataclass(frozen=True)
class ScrollArea:
    accessibility: Accessibility
    handle: object

    def turn(self, direction: str) -> bool:
        """Ask the area to move one page up or down through its own accessibility action.

        Returns:
            Whether it took the request: False when it is at that end already or cannot do it.
        """
        page = page_position(self.accessibility, self.handle)
        if page is not None and page.position is not None and at_edge(page.position, direction):
            return False

        answer = self.accessibility.AS.AXUIElementPerformAction(self.handle, PAGE_ACTIONS[direction])

        return (answer[0] if isinstance(answer, tuple) else answer) == 0


def areas_around(accessibility: Accessibility, handles: Iterable[object]) -> list[ScrollArea]:
    """The scroll areas that hold these elements, each once, in the order of the elements."""
    parents = dict.fromkeys(accessibility.attr_raw(handle, "AXParent") for handle in handles)
    areas = dict.fromkeys(_area_from(accessibility, parent) for parent in parents)

    return [ScrollArea(accessibility, area) for area in areas if area is not None]


def _area_from(accessibility: Accessibility, handle: object | None) -> object | None:
    for _ in range(MAX_LEVELS):
        if handle is None or accessibility.attr_raw(handle, "AXRole") == SCROLL_AREA:
            return handle
        handle = accessibility.attr_raw(handle, "AXParent")

    return None
