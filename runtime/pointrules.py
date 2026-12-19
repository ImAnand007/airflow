from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace

from . import ground, groundboard, pointclipboard, pointwords, surface
from .actions import Action
from .snapshot import Element, Snapshot
from .safety import Risk, classify

# A click or a drag on a point has no control's name to be judged by. Before it is made, the point
# is grounded (finite, inside the element and the window, and named by accessibility when it can
# be), what is at it is read on this Mac, and the same rules that judge a press by its control's
# name judge that. What cannot be read is asked about; nothing is clicked blind.
UNSEEN = "unseen"                    # the pack's question for a place that could not be read
CLICK_REACH_IN_POINTS = 8.0          # a drag that ends this close to where it began is a click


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
          read: ReadPoint | None = None, lang: str = "en") -> Judged:
    """What the rules say of a click (press, open), a secondary click (menu) or a drag on points."""
    if element is None or snapshot.get(action.target) is not element:
        return Judged(failure=ground.explain("no_bounds", lang))

    start = ground.relative(element.frame, action.start)
    end = ground.relative(element.frame, action.end) if action.end is not None else None
    missed = start if not start.is_grounded else end
    if missed is not None and missed.point is None:
        return Judged(failure=ground.explain(missed.reason, lang))

    points = [start.point]
    if end is not None and end.point != start.point:
        points.append(end.point)

    pid = (snapshot.app or {}).get("pid")
    frame = element.frame if element.kind == surface.SURFACE_KIND else None
    observations = []
    for point in points:
        board = frame if point == points[-1] else None
        under = read(reader, pid, *point) if read else pointwords.under(reader, pid, *point, surface_frame=board)
        if not under.inside:
            return Judged(failure=ground.explain("outside_the_window", lang))

        anchor = ground.anchor_label(snapshot, point, ambiguous=None)
        live_name = getattr(under, "name", "")
        if anchor is None and (under.words or live_name or not element.seen or len(points) > 1):
            return Judged(failure=ground.explain("ambiguous", lang))

        observations.append(Evidence(point, under.readable, under.words, live_name, anchor or ""))

    found = tuple(observations)
    if action.verb in pointclipboard.POINT_VERBS:
        evidence = [(place.point, place.label) for place in found]
        if pointclipboard.has_clipboard_control(snapshot, element, evidence):
            return Judged(failure=pointclipboard.REFUSAL)

    labels = getattr(under, "labels", [])
    square = groundboard.destination(frame, labels, (points[-1], found[-1].label)) if frame else None
    if square is not None and not square.is_grounded:
        return Judged(failure=ground.explain(square.reason, lang))

    judged = _classify(action, snapshot, found)
    if square is not None and judged.risk is None:
        question = ground.explain("board_question", lang).format(square=square.square)
        return replace(judged, risk=Risk("board", question))
    if (frame and groundboard.is_board_frame(frame) and square is None
            and not found[-1].anchor and judged.risk is None):
        return replace(judged, risk=Risk("send", "", ask=UNSEEN))

    return judged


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
