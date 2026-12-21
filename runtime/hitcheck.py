from __future__ import annotations

from vendor.opendive.mac import tree as T

from . import ground, livecontrol, pointwords
from .snapshot import Element, Snapshot

FRAME_TOLERANCE_IN_POINTS = 0.5


def hit_test(reader: object, x: float, y: float, snapshot: Snapshot | None) -> object | None:
    if snapshot is None or not snapshot.app.get("pid"):
        return None
    try:
        return pointwords.element_at(reader, int(snapshot.app["pid"]), x, y)
    except Exception:  # noqa: BLE001  a hit test that fails verifies nothing
        return None


def hit_verifies(reader: object, element: Element, x: float, y: float,
                 snapshot: Snapshot | None) -> bool:
    hit = hit_test(reader, x, y, snapshot)

    return hit is not None and element.handle is not None and hit == element.handle


def live_frame(reader: object, element: Element) -> list[float] | None:
    accessibility = getattr(reader, "ax", None)
    if element.handle is None or accessibility is None:
        return None
    attributes = livecontrol.live_attrs(accessibility, element.handle, ["AXFrame", "AXPosition", "AXSize"])

    return T.frame_of(attributes)


def same_frame(before: list[float] | None, after: list[float] | None) -> bool:
    if not ground.is_frame(before) or not ground.is_frame(after):
        return False

    return all(abs(left - right) <= FRAME_TOLERANCE_IN_POINTS
               for left, right in zip(before, after, strict=True))


def still_hits_point(reader: object, element: Element | None, x: float, y: float,
                     snapshot: Snapshot | None) -> bool:
    if element is None or element.seen:
        return True
    live = live_frame(reader, element)
    if live is not None:
        if not same_frame(element.frame, live) or not ground.inside(live, (x, y)):
            return False
    hit = hit_test(reader, x, y, snapshot)
    if hit is None:
        return True

    return element.handle is not None and hit == element.handle
