from __future__ import annotations

from collections.abc import Callable, Mapping

from . import ground, livecontrol, pointwords, surface
from .snapshot import Element, Snapshot

FRAME_TOLERANCE_IN_POINTS = 0.5
FRAME_ATTRIBUTE_NAMES = ["AXFrame", "AXPosition", "AXSize"]
HIT_ATTRIBUTE_NAMES = ["AXRole", "AXTitle", "AXDescription", "AXHelp", "AXValue", "AXFrame", "AXParent"]


def hit_test(reader: object, x: float, y: float, snapshot: Snapshot | None) -> object | None:
    """What the app's accessibility tree answers at a screen point, None when it cannot be asked."""
    if snapshot is None or not snapshot.app.get("pid"):
        return None
    try:
        return pointwords.element_at(reader, int(snapshot.app["pid"]), x, y)
    except Exception:  # noqa: BLE001  a hit test that fails verifies nothing
        return None


def hit_verifies(reader: object, element: Element, x: float, y: float,
                 snapshot: Snapshot | None) -> bool:
    """Whether the live hit at (x, y) is the element, a child of it, or a layer its point rules accept."""
    hit = hit_test(reader, x, y, snapshot)

    return _hit_matches(reader, element, hit, x, y)


def live_frame(reader: object, element: Element) -> list[float] | None:
    """The element's frame read live, None when it cannot be read."""
    accessibility = getattr(reader, "ax", None)
    if element.handle is None or accessibility is None:
        return None
    attributes = livecontrol.live_attrs(accessibility, element.handle, FRAME_ATTRIBUTE_NAMES)

    return _frame_from_attributes(attributes)


def same_frame(before: list[float] | None, after: list[float] | None) -> bool:
    """Whether two frames place the element in the same rectangle within the tolerance."""
    if not ground.is_frame(before) or not ground.is_frame(after):
        return False

    return all(abs(left - right) <= FRAME_TOLERANCE_IN_POINTS
               for left, right in zip(before, after, strict=True))


def still_hits_point(reader: object, element: Element | None, x: float, y: float,
                     snapshot: Snapshot | None) -> bool:
    """Whether the live frame or the live hit still verifies the element at (x, y)."""
    if element is None or element.seen:
        return True

    verified = False
    live = live_frame(reader, element)
    if live is not None:
        if not same_frame(element.frame, live) or not ground.inside(live, (x, y)):
            return False
        verified = True

    hit = hit_test(reader, x, y, snapshot)
    if hit is not None:
        if not _hit_matches(reader, element, hit, x, y):
            return False
        verified = True

    return verified


def _hit_matches(reader: object, element: Element, hit: object | None, x: float, y: float) -> bool:
    handle = element.handle
    if hit is None or handle is None:
        return False
    parent = _parent_of(reader)
    if hit == handle or surface.reaches(hit, handle, parent):
        return True
    if element.kind != surface.SURFACE_KIND:
        return False
    if surface.reaches(handle, hit, parent):
        return True
    attributes = _attributes(reader, hit)

    return (_stacked_surface(reader, element, attributes, x, y)
            or _passive_over_surface(reader, element, attributes, x, y))


def _stacked_surface(reader: object, element: Element, attributes: Mapping[str, object],
                     x: float, y: float) -> bool:
    frame = attributes.get("AXFrame")
    if not ground.is_frame(frame) or not ground.inside(frame, (x, y)):
        return False
    node = {"role": attributes.get("AXRole"), "frame": frame,
            "in_web": _page_of(reader, attributes.get("AXParent")) is not None}
    if not surface.is_surface(node, str(attributes.get("AXTitle") or "").strip()):
        return False

    return surface.covers(frame, element.frame)


def _passive_over_surface(reader: object, element: Element, attributes: Mapping[str, object],
                          x: float, y: float) -> bool:
    frame = attributes.get("AXFrame")
    if not ground.is_frame(frame) or not ground.inside(frame, (x, y)):
        return False
    if not ground.is_frame(element.frame) or not ground.inside(element.frame, (x, y)):
        return False
    if not surface.is_passive(attributes.get("AXRole"), pointwords.name_from(attributes)):
        return False
    if not surface.covers(frame, element.frame):
        return False
    ancestors = surface.ancestors_of(element.handle, _parent_of(reader))

    return _plain_under_page(reader, attributes.get("AXParent"), ancestors)


def _plain_under_page(reader: object, node: object | None, ancestors: tuple[object, ...]) -> bool:
    for _ in range(surface.MAX_ANCESTORS):
        if node is None:
            return False
        if node in ancestors:
            return _page_of(reader, node) is not None
        attributes = _attributes(reader, node)
        if not surface.is_passive(attributes.get("AXRole"), pointwords.name_from(attributes)):
            return False
        node = attributes.get("AXParent")

    return False


def _page_of(reader: object, handle: object | None) -> object | None:
    node = handle
    for _ in range(surface.MAX_ANCESTORS):
        if node is None:
            return None
        attributes = _attributes(reader, node)
        if attributes.get("AXRole") == surface.WEB_AREA_ROLE:
            return node
        node = attributes.get("AXParent")

    return None


def _attributes(reader: object, handle: object) -> dict[str, object]:
    return livecontrol.live_attrs(getattr(reader, "ax", None), handle, HIT_ATTRIBUTE_NAMES)


def _parent_of(reader: object) -> Callable[[object], object | None]:
    bridge = getattr(reader, "ax", None)
    attr_raw = getattr(bridge, "attr_raw", None)
    if not callable(attr_raw):
        return lambda handle: None

    return lambda handle: attr_raw(handle, "AXParent")


def _frame_from_attributes(attributes: Mapping[str, object]) -> list[float] | None:
    frame = _numbers(attributes.get("AXFrame"), 4)
    if frame is not None and ground.is_frame(frame):
        return frame
    position = _numbers(attributes.get("AXPosition"), 2)
    size = _numbers(attributes.get("AXSize"), 2)
    if position is None or size is None:
        return None
    frame = [*position, *size]

    return frame if ground.is_frame(frame) else None


def _numbers(value: object, count: int) -> list[float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != count:
        return None
    if not all(ground.is_finite(number) for number in value):
        return None

    return [float(number) for number in value]
