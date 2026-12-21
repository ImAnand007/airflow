from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from vendor.opendive.mac.tree import frame_of

from .background.verify import VERTICAL_SCROLL_BAR, Position, at_edge, page_position
from .backgroundedit import Accessibility

SCROLL_AREA = "AXScrollArea"
PAGE_ACTIONS = {"down": "AXScrollDownByPage", "up": "AXScrollUpByPage"}
FRAME_ATTRIBUTES = ("AXFrame", "AXPosition", "AXSize")
MAX_LEVELS = 6                               # from a list to the area it scrolls in


@dataclass(frozen=True)
class ScrollArea:
    accessibility: Accessibility
    handle: object

    def turn(self, direction: str) -> bool:
        """Move the area one page up or down through its own accessibility action, or else by its scroll bar.

        Returns:
            Whether it took the request: False when it is at that end already or cannot do it.
        """
        page = page_position(self.accessibility, self.handle)
        if page is not None and page.position is not None and at_edge(page.position, direction):
            return False

        answer = self.accessibility.AS.AXUIElementPerformAction(self.handle, PAGE_ACTIONS[direction])
        if (answer[0] if isinstance(answer, tuple) else answer) == 0:
            return True

        return page is not None and page.position is not None and self._slide(page.position, direction)

    def _slide(self, position: Position, direction: str) -> bool:
        """Set the scroll bar one page further, for a list that advertises the page action and refuses it."""
        span = (position.maximum - position.minimum) * self._page_share()
        value = position.value + (span if direction == "down" else -span)
        value = min(max(value, position.minimum), position.maximum)
        bar = self.accessibility.attr_raw(self.handle, VERTICAL_SCROLL_BAR)

        return value != position.value and self.accessibility.set_attr(bar, "AXValue", value) == 0

    def _page_share(self) -> float:
        """What part of the bar's range one page takes: 0 when the size of the content is not known."""
        visible = self._extent([self.handle])
        contents = self.accessibility.attr_raw(self.handle, "AXContents") or ()
        hidden = max(map(self._length, contents), default=0.0) - visible

        return min(1.0, visible / hidden) if hidden > 0 else 0.0

    def _length(self, content: object) -> float:
        """How tall some content is with what is out of view: a list may only report the height it shows."""
        parts = self.accessibility.attr_raw(content, "AXChildren") or ()

        return max(self._extent([content]), self._extent([parts[0], parts[-1]]) if parts else 0.0)

    def _extent(self, nodes: Iterable[object]) -> float:
        frames = [frame_of(self.accessibility.attrs(node, FRAME_ATTRIBUTES) or {}) for node in nodes]
        known = [frame for frame in frames if frame]

        return max(y + height for _, y, _, height in known) - min(frame[1] for frame in known) if known else 0.0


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
