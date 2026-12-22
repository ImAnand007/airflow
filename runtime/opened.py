from __future__ import annotations

from collections.abc import Sequence
from math import dist
from typing import TYPE_CHECKING

from . import ground, surface

if TYPE_CHECKING:
    from .snapshot import Element, Snapshot

SAME_CONTROL_DISTANCE = 24     # a control that takes another name, as a card that is turned over, keeps its middle
ALWAYS_THERE_KINDS = frozenset({"menu", surface.SURFACE_KIND})


def has_opened_controls(before: Snapshot, after: Snapshot, clicked: Sequence[ground.Frame]) -> bool:
    """Whether controls came up away from the places clicked, as those of a panel, a menu or another view.

    Args:
        before: The read the first click was made on.
        after: The read of what the clicks left.
        clicked: The part of the screen around each click.
    """
    names = {(element.kind, element.label) for element in before.elements}
    middles = [_middle(element.frame) for element in before.elements if ground.is_frame(element.frame)]
    newly_named = [element for element in after.elements
                   if _is_control(element) and (element.kind, element.label) not in names]

    return any(not _is_at_a_known_place(element, middles, clicked) for element in newly_named)


def _is_control(element: Element) -> bool:
    return element.kind not in ALWAYS_THERE_KINDS and not element.seen and not element.offscreen


def _is_at_a_known_place(element: Element, middles: Sequence[ground.Point], clicked: Sequence[ground.Frame]) -> bool:
    if not ground.is_frame(element.frame):
        return False

    middle = _middle(element.frame)
    is_where_one_was = any(dist(middle, known) <= SAME_CONTROL_DISTANCE for known in middles)

    return is_where_one_was or any(ground.inside(frame, middle) for frame in clicked)


def _middle(frame: ground.Frame) -> ground.Point:
    left, top, width, height = frame

    return left + width / 2, top + height / 2
