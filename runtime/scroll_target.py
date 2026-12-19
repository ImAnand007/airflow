from __future__ import annotations

from collections.abc import Iterable

from .snapshot import Element

DEFAULT_TOP_MARGIN = 120.0
DEFAULT_TOP_SHARE = 0.25
MAXIMUM_TOP_SHARE = 0.6


def compute_scroll_zone(area: list[float] | None, elements: Iterable[Element]) -> list[float] | None:
    """The part of the window a scroll may aim at, or None when its area is unusable.

    Args:
        area: The front window frame, x, y, width, height.
        elements: Elements of the snapshot, whose visible page frames set the top edge.

    Returns:
        The window below its toolbars, or None when the window has no usable area.
    """
    if not area or area[2] <= 0 or area[3] <= 0:
        return None

    frames = [
        element.frame for element in elements
        if element.in_web and not element.offscreen and element.frame
        and element.frame[2] > 0 and element.frame[3] > 0
    ]
    default_top = area[1] + min(DEFAULT_TOP_MARGIN, area[3] * DEFAULT_TOP_SHARE)
    top = min((frame[1] for frame in frames), default=default_top)
    top = min(max(top, area[1]), area[1] + area[3] * MAXIMUM_TOP_SHARE)

    return [area[0], top, area[2], area[1] + area[3] - top]
