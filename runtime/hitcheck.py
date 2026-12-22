from __future__ import annotations

from collections.abc import Callable, Mapping

from . import ground, livecontrol, pointrules, pointwords, surface
from .actions import Action
from .pointfresh import control_at
from .snapshot import Element, Snapshot

FRAME_TOLERANCE_IN_POINTS = 0.5
FRAME_ATTRIBUTE_NAMES = ["AXFrame", "AXPosition", "AXSize"]
HIT_ATTRIBUTE_NAMES = list(pointrules.LIVE_ATTRIBUTES)
CONTENT_ROLES = (*surface.PASSIVE_ROLES, "AXCell")
ROW_CONTENT_ROLES = (*CONTENT_ROLES, "AXTextField")       # native lists write the name of a row in a field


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

    return _hit_matches(reader, element, hit, x, y, snapshot)


def center_check(reader: object) -> Callable[[Element, Snapshot], bool]:
    """How a caller without a reader asks whether nothing covers the middle of an element of a read."""
    def is_uncovered(element: Element, snapshot: Snapshot) -> bool:
        if not ground.is_frame(element.frame):
            return False
        left, top, width, height = element.frame

        return hit_verifies(reader, element, left + width / 2, top + height / 2, snapshot)

    return is_uncovered


def point_check(reader: object, read: pointrules.ReadPoint | None = None,
                ) -> Callable[[Action, Snapshot, list[float] | None], bool]:
    """How a caller without a reader asks whether a line on points has no risk and nothing over its places."""
    def is_open(action: Action, snapshot: Snapshot, origin: list[float] | None) -> bool:
        element = snapshot.get(action.target)
        judged = pointrules.judge(action, snapshot, element, reader, read=read, origin=origin)
        if judged.failure or not all(place.readable for place in judged.found):
            return False
        if judged.risk is not None and judged.risk.ask != pointrules.UNSEEN:
            return False

        return all(_is_in_reach(reader, element, place.point, snapshot) for place in judged.found)

    return is_open


def _is_in_reach(reader: object, surface_element: Element, point: ground.Point, snapshot: Snapshot) -> bool:
    """Whether nothing covers what the read has at a point: a control of the page or the surface itself."""
    beneath = control_at(snapshot, point) or surface_element
    if beneath.seen:
        return _is_bare_page(reader, hit_test(reader, *point, snapshot))

    return hit_verifies(reader, beneath, *point, snapshot)


def _is_bare_page(reader: object, hit: object | None) -> bool:
    """Whether what is at a point is a page or plain content of it with no name: no control and no text."""
    attributes = _attributes(reader, hit)
    if attributes.get("AXRole") == surface.WEB_AREA_ROLE:
        return True

    return (surface.is_passive(attributes.get("AXRole"), pointwords.name_from(attributes))
            and pointrules.page_of(reader.ax, hit) is not None)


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
        if not _hit_matches(reader, element, hit, x, y, snapshot):
            return False
        verified = True

    return verified


def _hit_matches(reader: object, element: Element, hit: object | None, x: float, y: float,
                 snapshot: Snapshot | None) -> bool:
    handle = element.handle
    if hit is None or handle is None or snapshot is None:
        return False
    if hit == handle:
        return True

    parent = _parent_of(reader)
    if surface.reaches(hit, handle, parent):
        roles = ROW_CONTENT_ROLES if element.kind in ("row", "cell") else CONTENT_ROLES
        return _passive_descendant(reader, hit, handle, roles)
    if element.kind != surface.SURFACE_KIND:
        return False
    if surface.reaches(handle, hit, parent):
        return True

    live = pointrules.Live(reader, reader.ax, snapshot.app["pid"], element, surface.ancestors_of(handle, parent))
    found = pointrules.Hit(hit, _attributes(reader, hit), (x, y))
    return pointrules.matches_layer(live, found, dragging=True)


def _passive_descendant(reader: object, hit: object, target: object, roles: tuple[str, ...]) -> bool:
    current = hit
    for _ in range(surface.MAX_ANCESTORS):
        if current == target:
            return True
        attributes = _attributes(reader, current)
        if attributes.get("AXRole") not in roles:
            return False
        current = attributes.get("AXParent")
        if current is None:
            return False

    return False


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
