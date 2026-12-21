from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace

from . import ground, pointclipboard, pointwords, surface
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
HIT_ATTRIBUTES = ("AXRole", "AXTitle", "AXDescription", "AXHelp", "AXFrame", "AXParent")
STEP_ATTRIBUTES = ("AXRole", "AXParent")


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
    if _hits_surface(reader, snapshot, element, found):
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


def _hits_surface(reader: object, snapshot: Snapshot, element: Element, found: tuple[Evidence, ...]) -> bool:
    pid = (snapshot.app or {}).get("pid")
    bridge = getattr(reader, "ax", None)
    if not pid or bridge is None or element.handle is None:
        return False

    try:
        return all(_at_the_surface(reader, bridge, pid, element, place) for place in found)
    except (AttributeError, TypeError, ValueError, OSError, RuntimeError):
        return False


def _at_the_surface(reader: object, bridge: object, pid: int, element: Element, place: Evidence) -> bool:
    """Whether what the live tree has at a point is the named surface, another one laid over it, or
    content laid over it that is not a control."""
    hit = pointwords.element_at(reader, pid, *place.point)
    if surface.holds(hit, element.handle, _parent_of(bridge)):
        return True

    raw = _attributes(bridge, hit, HIT_ATTRIBUTES)
    if _stacked_surface(bridge, element, place.point, raw):
        return True

    return _passive_over_surface(bridge, hit, element, place.point, raw)


def _stacked_surface(bridge: object, element: Element, point: tuple[float, float], raw: dict) -> bool:
    """Whether the hit is another drawing surface a page laid over the same place as the named one."""
    frame = raw.get("AXFrame")
    if not ground.is_frame(frame) or not ground.inside(frame, point):
        return False
    node = {"role": raw.get("AXRole"), "frame": frame, "in_web": _inside_a_page(bridge, raw.get("AXParent"))}
    if not surface.is_surface(node, str(raw.get("AXTitle") or "").strip()):
        return False

    return surface.covers(frame, element.frame)


def _passive_over_surface(bridge: object, hit: object, element: Element, point: tuple[float, float],
                          raw: dict) -> bool:
    """Whether the hit is content a page laid over the surface and not a control on it: a nameless
    group, text or picture with no press-like action, under an ancestor it shares with the surface."""
    frame = raw.get("AXFrame")
    if not ground.is_frame(frame) or not ground.inside(frame, point):
        return False
    if not ground.is_frame(element.frame) or not ground.inside(element.frame, point):
        return False

    actions = _actions_of(bridge, hit)
    if actions is None:
        return False
    if not surface.is_passive(raw.get("AXRole"), actions, pointwords.name_from(raw)):
        return False

    return surface.shares_ancestor(hit, element.handle, _parent_of(bridge))


def _actions_of(bridge: object, hit: object) -> frozenset[str] | None:
    """The actions a live element advertises, None when they cannot be read."""
    copy_names = getattr(getattr(bridge, "AS", None), "AXUIElementCopyActionNames", None)
    if hit is None or not callable(copy_names):
        return None

    try:
        outcome = copy_names(hit, None)
    except (AttributeError, TypeError, ValueError, OSError, RuntimeError):
        return None
    if not isinstance(outcome, tuple) or len(outcome) < 2 or outcome[0] != 0:
        return None

    names = outcome[1]
    if names is None or isinstance(names, (str, bytes, dict)):
        return None

    return frozenset(str(name) for name in names)


def _inside_a_page(bridge: object, handle: object) -> bool:
    """Whether a live element is inside a page, read up from it: what makes a picture a surface."""
    node = handle
    for _ in range(surface.MAX_ANCESTORS):
        if node is None:
            return False
        raw = _attributes(bridge, node, STEP_ATTRIBUTES)
        if raw.get("AXRole") == surface.WEB_AREA_ROLE:
            return True

        node = raw.get("AXParent")

    return False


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
