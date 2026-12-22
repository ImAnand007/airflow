from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace

from . import ground, pointclipboard, pointwords, strictness, surface
from .actions import Action
from .snapshot import Element, Snapshot
from .safety import Risk, classify

# A click or a drag on a point has no control's name to be judged by. Before it is made, the point
# is grounded (finite, inside the element and the window, and named by accessibility when it can
# be), what is at it is read on this Mac, and the same rules that judge a press by its control's
# name judge that. The executor applies the active policy to unreadable points.
UNSEEN = "unseen"                    # the pack's question for a place that could not be read
CLICK_REACH_IN_POINTS = 8.0          # a drag that ends this close to where it began is a click
# What the live tree is asked about an element at a point, and about each step up from it.
LIVE_ATTRIBUTES = ("AXRole", "AXTitle", "AXDescription", "AXHelp", "AXValue", "AXFrame", "AXParent")


ReadPoint = Callable[[object, int | None, float, float], pointwords.Under]


@dataclass(frozen=True)
class Evidence:
    point: ground.Point
    readable: bool
    words: str
    live_name: str
    anchor: str

    @property
    def label(self) -> str:
        """Keep the live and snapshot names alongside the recognized text."""
        return ground.name_of(ground.name_of(self.words, self.live_name), self.anchor)


@dataclass(frozen=True)
class Judged:
    risk: Risk | None = None
    failure: str = ""                # why the action is not done at all
    snapshot: Snapshot | None = None # the read the question is about, with what was found at the point
    found: tuple[Evidence, ...] = ()


def judge(action: Action, snapshot: Snapshot, element: Element, reader: object,
          read: ReadPoint | None = None, lang: str = "en",
          origin: list[float] | None = None) -> Judged:
    """What the rules say of a click (press, open), a secondary click (menu) or a drag on points.

    `origin` is the frame the points of the line are counted from: the element a picture shows when
    the planner was shown one, and the named element itself when it was not. Either way the point
    must also fall inside the element the line names, so a picture never sends it to a neighbour.
    """
    if element is None or snapshot.get(action.target) is not element:
        return Judged(failure=ground.explain("no_bounds", lang))

    frame = origin if ground.is_frame(origin) else element.frame
    start = ground.relative(frame, action.start)
    end = ground.relative(frame, action.end) if action.end is not None else None
    for place in (start, end):
        if place is not None and not _on_element(place, element):
            return Judged(failure=_outside(place, origin, element, lang))

    points = [start.point]
    if end is not None and end.point != start.point:
        points.append(end.point)

    pid = (snapshot.app or {}).get("pid")
    observations = []
    for point in points:
        under = (read or pointwords.under)(reader, pid, *point)
        if not under.inside:
            return Judged(failure=ground.explain("outside_the_window", lang))

        anchor = ground.anchor_label(snapshot, point, ambiguous=None)
        live_name = getattr(under, "name", "")
        if anchor is None and not strictness.is_strict():
            anchor = " | ".join(dict.fromkeys(ground.anchors(snapshot, point)))
        if anchor is None:
            return Judged(failure=ground.explain("ambiguous", lang))

        observations.append(Evidence(point, under.readable, under.words, live_name, anchor or ""))

    found = tuple(observations)
    if action.verb in pointclipboard.POINT_VERBS:
        evidence = [(place.point, place.label) for place in found]
        if pointclipboard.has_clipboard_control(snapshot, element, evidence):
            return Judged(failure=pointclipboard.REFUSAL)

    judged = _classify(action, snapshot, found)
    if judged.risk or element.kind != surface.SURFACE_KIND or found[-1].label:
        return judged
    if _hits_surface(reader, snapshot, element, found, action):
        return judged

    return replace(judged, risk=Risk("send", "", ask=UNSEEN))


def _on_element(place: ground.Grounded, element: Element) -> bool:
    """Whether a grounded point falls inside the element the line named."""
    return place.is_grounded and ground.is_frame(element.frame) and ground.inside(element.frame, place.point)


def _outside(place: ground.Grounded, origin: list[float] | None, element: Element, lang: str) -> str:
    """The sentence for a point that missed the named element, with its place in the picture."""
    if place.reason in ("not_a_number", "no_bounds") or not ground.is_frame(element.frame):
        return ground.explain(place.reason or "no_bounds", lang)
    if not ground.is_frame(origin):
        return ground.explain("outside_the_element", lang)

    left, top = round(element.frame[0] - origin[0]), round(element.frame[1] - origin[1])
    size = f"{round(element.frame[2])} x {round(element.frame[3])}"

    return f"{ground.explain('outside_the_element', lang)} (element at {left} {top}, {size})"


@dataclass(frozen=True)
class Live:
    """The live tree around a named surface: the reader, its accessibility bridge, the window's pid,
    the surface element and the elements it is inside, nearest first."""
    reader: object
    bridge: object
    pid: int
    element: Element
    ancestors: tuple[object, ...]


@dataclass(frozen=True)
class Hit:
    """What the live tree answers at a point: the handle, the attributes read for it and the point."""
    handle: object
    attributes: dict
    point: tuple[float, float]


def _hits_surface(reader: object, snapshot: Snapshot, element: Element, found: tuple[Evidence, ...],
                  action: Action) -> bool:
    pid = (snapshot.app or {}).get("pid")
    bridge = getattr(reader, "ax", None)
    if not pid or bridge is None or element.handle is None:
        return False

    try:
        live = Live(reader, bridge, pid, element, surface.ancestors_of(element.handle, _parent_of(bridge)))
        return all(_at_the_surface(live, place, action) for place in found)
    except (AttributeError, TypeError, ValueError, OSError, RuntimeError):
        return False


def _at_the_surface(live: Live, place: Evidence, action: Action) -> bool:
    """Whether what the live tree has at a point is the named surface, another one laid over it, or
    plain content a drag crosses."""
    handle = pointwords.element_at(live.reader, live.pid, *place.point)
    if surface.holds(handle, live.element.handle, _parent_of(live.bridge)):
        return True

    hit = Hit(handle, _attributes(live.bridge, handle, LIVE_ATTRIBUTES), place.point)
    return matches_layer(live, hit, action.verb == "drag")


def matches_layer(live: Live, hit: Hit, dragging: bool) -> bool:
    """Whether an overlapping layer belongs to the same drawing surface."""
    if _stacked_surface(live, hit):
        return True
    return dragging and _passive_over_surface(live, hit)


def _stacked_surface(live: Live, hit: Hit) -> bool:
    """Whether the hit is another drawing surface a page laid over the same place as the named one."""
    frame = hit.attributes.get("AXFrame")
    if not ground.is_frame(frame) or not ground.inside(frame, hit.point):
        return False
    node = {"role": hit.attributes.get("AXRole"), "frame": frame,
            "in_web": page_of(live.bridge, hit.attributes.get("AXParent")) is not None}
    if not surface.is_surface(node, str(hit.attributes.get("AXTitle") or "").strip()):
        return False

    return surface.covers(frame, live.element.frame)


def _passive_over_surface(live: Live, hit: Hit) -> bool:
    """Whether the hit is a layer of the surface and not a control on it: a nameless plain container
    or static content that covers the surface, under an ancestor it shares with the surface."""
    frame = hit.attributes.get("AXFrame")
    if not ground.is_frame(frame) or not ground.inside(frame, hit.point):
        return False
    if not ground.is_frame(live.element.frame) or not ground.inside(live.element.frame, hit.point):
        return False
    if not surface.is_passive(hit.attributes.get("AXRole"), pointwords.name_from(hit.attributes)):
        return False
    if not surface.covers(frame, live.element.frame):
        return False

    return _plain_under_the_page(live, hit)


def _plain_under_the_page(live: Live, hit: Hit) -> bool:
    """Whether the hit is plain content tied to the surface inside its own page: every element
    between the hit and the ancestor it shares with the surface is plain, and that ancestor is
    drawn on a page. A control, a name or another page in between is not the surface's own layer."""
    node = hit.attributes.get("AXParent")
    for _ in range(surface.MAX_ANCESTORS):
        if node is None:
            return False
        if node in live.ancestors:
            return page_of(live.bridge, node) is not None

        attributes = _attributes(live.bridge, node, LIVE_ATTRIBUTES)
        if not surface.is_passive(attributes.get("AXRole"), pointwords.name_from(attributes)):
            return False

        node = attributes.get("AXParent")

    return False


def page_of(bridge: object, handle: object) -> object:
    """The page an element is drawn on, read up from it, None when no page is above it."""
    node = handle
    for _ in range(surface.MAX_ANCESTORS):
        if node is None:
            return None

        attributes = _attributes(bridge, node, LIVE_ATTRIBUTES)
        if attributes.get("AXRole") == surface.WEB_AREA_ROLE:
            return node

        node = attributes.get("AXParent")

    return None


def _attributes(bridge: object, handle: object, names: tuple[str, ...]) -> dict:
    """The named accessibility attributes of a live element, in one round trip, {} when unreadable."""
    attrs = getattr(bridge, "attrs", None)
    if handle is None or not callable(attrs):
        return {}

    return attrs(handle, list(names)) or {}


def _parent_of(bridge: object) -> Callable[[object], object | None]:
    """The step from an element to what it is inside, through the reader's own bridge."""
    attr_raw = getattr(bridge, "attr_raw", None)
    if not callable(attr_raw):
        return lambda handle: None

    return lambda handle: attr_raw(handle, "AXParent")


def _classify(action: Action, snapshot: Snapshot, found: tuple[Evidence, ...]) -> Judged:
    if action.verb == "menu":
        return Judged(risk=classify(action, snapshot), snapshot=snapshot, found=found)
    if not all(place.readable for place in found):
        return Judged(risk=Risk("send", "", ask=UNSEEN), snapshot=snapshot, found=found)
    if math.dist(found[0].point, found[-1].point) >= CLICK_REACH_IN_POINTS:
        return _a_drop(action, snapshot, found)

    element = snapshot.get(action.target)
    words = found[0].label if len(found) == 1 else ground.name_of(found[0].label, found[-1].label)
    if not words and element.seen:
        return Judged(risk=Risk("send", "", ask=UNSEEN), snapshot=snapshot, found=found)
    named = _named(snapshot, element, words) if words else snapshot
    risk = classify(Action("press", target=action.target), named)
    if risk is None and named is not snapshot:
        risk = classify(Action("press", target=action.target), snapshot)
    return Judged(risk=risk, snapshot=named, found=found)


def _a_drop(action: Action, snapshot: Snapshot, found: tuple[Evidence, ...]) -> Judged:
    destination_id = max(element.id for element in snapshot.elements) + 1
    drag = Action("drag", target=action.target, target2=destination_id)
    # Exact names such as the trash must also be classified on their own.
    for label in found[-1].label.split(" | "):
        place = Element(destination_id, "AXGroup", "button", label, seen=True)
        named = replace(snapshot, elements=[*snapshot.elements, place])
        risk = classify(drag, named)
        if risk is not None:
            return Judged(risk=risk, snapshot=named, found=found)

    return Judged(risk=classify(action, snapshot), snapshot=snapshot, found=found)


def _named(snapshot: Snapshot, element: Element, words: str) -> Snapshot:
    return replace(snapshot, elements=[replace(e, label=words) if e.id == element.id else e for e in snapshot.elements])


def change_reason(previous: Judged, current: Judged) -> str | None:
    """Explain a mismatch between the approved point and the final read."""
    if current.failure:
        return current.failure
    if current.found == previous.found and current.risk == previous.risk:
        return None
    return "what is at the point changed before dispatch"
