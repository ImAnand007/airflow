from __future__ import annotations

from dataclasses import replace

from . import livecontrol, strictness
from .hitcheck import hit_test, live_frame, same_frame
from .snapshot import Element, Snapshot

PARENTS_ASKED = 3     # what is under a point is often the text inside the control


def find_again(reader: object, element: Element, snapshot: Snapshot | None) -> None:
    """Tie a control to the one its app drew in its place when it was clicked, if that is what happened."""
    accessibility = getattr(reader, "ax", None)
    if strictness.is_strict() or accessibility is None or element.handle is None or not element.frame or not element.label:
        return
    if livecontrol.control_attributes(accessibility, element).get("AXRole"):
        return

    left, top, width, height = element.frame
    under = hit_test(reader, left + width / 2, top + height / 2, snapshot)
    for _ in range(PARENTS_ASKED):
        if under is None:
            return
        again = replace(element, handle=under)
        if livecontrol.still_same(accessibility, again) and same_frame(element.frame, live_frame(reader, again)):
            element.handle = under
            return
        under = accessibility.attr_raw(under, "AXParent")
