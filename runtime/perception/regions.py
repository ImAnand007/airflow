from __future__ import annotations

import math

from .. import controlaction, ground
from ..actions import Action
from ..droprisk import grip
from ..files.words import VERBS as FILE_VERBS
from ..ground import Frame
from ..snapshot import Element, Snapshot

Region = tuple[float, float, float, float]

POINT_REACH_IN_POINTS = 24.0
POINT_REGION_SIDE_IN_POINTS = POINT_REACH_IN_POINTS * 2.0
NO_VISUAL_KINDS = frozenset({"menu", "menuitem"})
POINT_VERBS = frozenset({"press", "open", "menu", "draw"})
REQUIRED_TARGET_VERBS = frozenset({"focus"})
OPTIONAL_TARGET_VERBS = frozenset({"type", "paste", "select_text", "copy"})
OPTIONAL_TARGET_NO_FOCUS_VERBS = frozenset({"note", "scroll"})
BARE_TEXT_VERBS = frozenset({"type", "paste"})
TARGETLESS_FOCUSED_VERBS = frozenset({"key", "select"})
INDEPENDENT_VERBS = frozenset({
    "open_app", "open_url", "open_path", "answer", "confirm", "done", "wait", "read", "look", "long", "note",
    *FILE_VERBS,
})
WINDOW_VERBS = frozenset({
    "save", "erase", "copy_page", "back", "forward", "tab", "window",
})


def regions_for(action: Action, snapshot: Snapshot,
                origin: list[float] | None = None) -> tuple[Region, ...] | None:
    """Return the global screen areas an action is expected to change.

    Args:
        action: Action whose target or points define the watched areas.
        snapshot: Read that resolved the action's element ids.
        origin: Frame the action's points are counted from when a picture was sent.

    Returns:
        A tuple of global regions, an empty tuple when only identity needs checking, or None when
        the target or its geometry is malformed or untrusted.
    """
    if origin is not None and not ground.is_frame(origin):
        return None
    if action.verb != "drag" and (action.target2 is not None or action.end is not None
                                  or action.dx is not None or action.dy is not None):
        return None
    if action.verb != "drag" and action.verb not in POINT_VERBS and action.start is not None:
        return None

    if action.verb == "drag":
        return _drag_regions(action, snapshot, origin)
    if action.verb in POINT_VERBS:
        return _point_verb_regions(action, snapshot, origin)
    if action.verb in REQUIRED_TARGET_VERBS:
        return _named_region(_lookup(snapshot, action.target))
    if action.verb in OPTIONAL_TARGET_VERBS:
        return _optional_target_regions(action, snapshot)
    if action.verb in OPTIONAL_TARGET_NO_FOCUS_VERBS:
        if action.target is None:
            return ()
        return _named_region(_lookup(snapshot, action.target))
    if action.verb in TARGETLESS_FOCUSED_VERBS:
        if action.target is not None:
            return None
        return _focused_regions(snapshot)
    if action.verb in INDEPENDENT_VERBS or action.verb in WINDOW_VERBS:
        if action.target is not None:
            return None
        return ()

    return None


def _drag_regions(action: Action, snapshot: Snapshot,
                  origin: list[float] | None) -> tuple[Region, ...] | None:
    if action.target2 is not None:
        if action.start is not None or action.end is not None or action.dx is not None or action.dy is not None:
            return None
        return _named_drag_regions(action, snapshot)
    if action.start is not None or action.end is not None:
        if action.start is None or action.end is None or action.dx is not None or action.dy is not None:
            return None
        return _point_drag_regions(action, snapshot, origin)
    if action.dx is None or action.dy is None:
        return None
    return _offset_drag_regions(action, snapshot)


def _named_drag_regions(action: Action, snapshot: Snapshot) -> tuple[Region, ...] | None:
    source = _lookup(snapshot, action.target)
    destination = _lookup(snapshot, action.target2)
    if source is None or destination is None:
        return None

    regions: list[Region] = []
    if not _collect_region(source, regions):
        return None
    if not _collect_region(destination, regions):
        return None

    return tuple(regions)


def _point_drag_regions(action: Action, snapshot: Snapshot,
                        origin: list[float] | None) -> tuple[Region, ...] | None:
    element = _lookup(snapshot, action.target)
    if element is None:
        return None
    start = _point_region(element, origin, action.start)
    end = _point_region(element, origin, action.end)
    if start is None or end is None:
        return None
    if _has_no_visual_area(element):
        return ()

    return start, end


def _offset_drag_regions(action: Action, snapshot: Snapshot) -> tuple[Region, ...] | None:
    element = _lookup(snapshot, action.target)
    if element is None:
        return None
    if not _is_finite_offset(action.dx) or not _is_finite_offset(action.dy):
        return None
    source_region = _frame_region(element.frame)
    if source_region is None:
        return () if _has_no_visual_area(element) else None

    start_x, start_y = grip(element)
    end_x = start_x + float(action.dx)
    end_y = start_y + float(action.dy)
    if not math.isfinite(end_x) or not math.isfinite(end_y):
        return None
    if _has_no_visual_area(element):
        return ()

    return source_region, _around(end_x, end_y)


def _point_verb_regions(action: Action, snapshot: Snapshot,
                        origin: list[float] | None) -> tuple[Region, ...] | None:
    if action.target is None:
        return None
    if action.start is None:
        return _named_region(_lookup(snapshot, action.target))

    element = _lookup(snapshot, action.target)
    if element is None:
        return None
    region = _point_region(element, origin, action.start)
    if region is None:
        return None
    if _has_no_visual_area(element):
        return ()

    return (region,)


def _optional_target_regions(action: Action, snapshot: Snapshot) -> tuple[Region, ...] | None:
    if action.target is not None:
        return _named_region(_lookup(snapshot, action.target))
    if action.verb == "copy" and action.text is not None:
        return ()
    receiver = controlaction.keyboard_element(snapshot.elements, None)
    if receiver is None and action.verb in BARE_TEXT_VERBS:
        receiver = _sole_editable_field(snapshot)

    return _receiver_region(receiver)


def _named_region(element: Element | None) -> tuple[Region, ...] | None:
    if element is None:
        return None
    if _has_no_visual_area(element):
        return ()
    region = _frame_region(element.frame)
    if region is None:
        return None
    return (region,)


def _collect_region(element: Element, regions: list[Region]) -> bool:
    if _has_no_visual_area(element):
        return True
    region = _frame_region(element.frame)
    if region is None:
        return False
    regions.append(region)
    return True


def _focused_regions(snapshot: Snapshot) -> tuple[Region, ...]:
    return _receiver_region(controlaction.keyboard_element(snapshot.elements, None))


def _receiver_region(element: Element | None) -> tuple[Region, ...]:
    if element is None or _has_no_visual_area(element):
        return ()
    region = _frame_region(element.frame)

    return () if region is None else (region,)


def _sole_editable_field(snapshot: Snapshot) -> Element | None:
    fields = controlaction.editable_text_fields(snapshot.elements)

    return fields[0] if len(fields) == 1 else None


def _lookup(snapshot: Snapshot, element_id: object) -> Element | None:
    if not isinstance(element_id, int) or isinstance(element_id, bool) or element_id < 0:
        return None
    return snapshot.get(int(element_id))


def _has_no_visual_area(element: Element) -> bool:
    return element.offscreen or element.kind in NO_VISUAL_KINDS


def _frame_region(frame: Frame | None) -> Region | None:
    if not ground.is_frame(frame):
        return None
    x, y, width, height = frame
    return float(x), float(y), float(width), float(height)


def _point_region(element: Element, origin: Frame | list[float] | None,
                  point: object) -> Region | None:
    element_frame = _frame_region(element.frame)
    if element_frame is None:
        return None
    base: object = origin if origin is not None else element.frame
    if not ground.is_frame(base):
        return None
    grounded = ground.relative(base, point)
    if not grounded.is_grounded or grounded.point is None:
        return None
    if not ground.inside(element_frame, grounded.point):
        return None

    return _around(*grounded.point)


def _around(x: float, y: float) -> Region:
    return (x - POINT_REACH_IN_POINTS, y - POINT_REACH_IN_POINTS,
            POINT_REGION_SIDE_IN_POINTS, POINT_REGION_SIDE_IN_POINTS)


def _is_finite_offset(value: object) -> bool:
    return ground.is_finite(value)
