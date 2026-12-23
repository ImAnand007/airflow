from __future__ import annotations

import time
from collections.abc import Iterable
from typing import Protocol

from vendor.opendive.mac.tree import frame_of

from . import target as command_target
from .backgroundedit import Accessibility
from .snapshot import Element
from .targetwindow import window_of

DEFAULT_TOP_MARGIN = 120.0
DEFAULT_TOP_SHARE = 0.25
MAXIMUM_TOP_SHARE = 0.6
PAGE_ROLE = "AXWebArea"
FRAME_ATTRIBUTES = ("AXFrame", "AXPosition", "AXSize")
PAGE_SEARCH_DEPTH = 12
PAGE_SEARCH_NODES = 300
PAGE_SEARCH_SECONDS = 0.3


class FrontReader(Protocol):
    ax: Accessibility

    def actual_front(self) -> dict | None:
        """The app the system has in front."""
        ...


def scroll_zone_in_front(reader: FrontReader) -> list[float] | None:
    """The part of the window in front a scroll may aim at, found without reading what the page holds."""
    front = command_target.actual_front(reader) or {}
    window = window_of(reader, int(front.get("pid") or 0))[0]
    if window is None:
        return None

    return _zone_below(_frame(reader.ax, window), _page_top(reader.ax, window))


def compute_scroll_zone(area: list[float] | None, elements: Iterable[Element]) -> list[float] | None:
    """The part of the window a scroll may aim at, or None when its area is unusable.

    Args:
        area: The front window frame, x, y, width, height.
        elements: Elements of the snapshot, whose visible page frames set the top edge.

    Returns:
        The window below its toolbars, or None when the window has no usable area.
    """
    frames = [
        element.frame for element in elements
        if element.in_web and not element.offscreen and element.frame
        and element.frame[2] > 0 and element.frame[3] > 0
    ]

    return _zone_below(area, min((frame[1] for frame in frames), default=None))


def _zone_below(area: list[float] | None, page_top: float | None) -> list[float] | None:
    if not area or area[2] <= 0 or area[3] <= 0:
        return None

    default_top = area[1] + min(DEFAULT_TOP_MARGIN, area[3] * DEFAULT_TOP_SHARE)
    top = default_top if page_top is None else page_top
    top = min(max(top, area[1]), area[1] + area[3] * MAXIMUM_TOP_SHARE)

    return [area[0], top, area[2], area[1] + area[3] - top]


def _page_top(accessibility: Accessibility, window: object) -> float | None:
    """Where the page starts: a scrolled page reports a top above the area that shows it, so the lower one counts."""
    deadline = time.monotonic() + PAGE_SEARCH_SECONDS
    level = [(window, None)]
    seen = 0
    for _ in range(PAGE_SEARCH_DEPTH):
        below = []
        for node, parent in level:
            seen += 1
            if seen > PAGE_SEARCH_NODES or time.monotonic() > deadline:
                return None
            if accessibility.attr_raw(node, "AXRole") == PAGE_ROLE:
                return _lowest_top(accessibility, node, parent)
            below.extend((child, node) for child in accessibility.attr_raw(node, "AXChildren") or ())
        level = below

    return None


def _lowest_top(accessibility: Accessibility, *nodes: object | None) -> float | None:
    frames = [_frame(accessibility, node) for node in nodes if node is not None]

    return max((frame[1] for frame in frames if frame), default=None)


def _frame(accessibility: Accessibility, node: object) -> list[float] | None:
    return frame_of(accessibility.attrs(node, FRAME_ATTRIBUTES) or {})
