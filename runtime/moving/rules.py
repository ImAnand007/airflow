from __future__ import annotations

from typing import Protocol

from .. import controlaction, ground, strictness
from .. import target as command_target
from ..actions import Action
from ..clipboard_shortcuts import normalized_keys
from ..safety import ActionPolicy, classify
from ..snapshot import Element, Snapshot
from ..surface import SURFACE_KIND

CLICKS = frozenset({"press", "open"})
STEERING_KEYS = ("up", "down", "left", "right")
KEYS_SENT_HERE = {"steer": STEERING_KEYS, "place": (*STEERING_KEYS, "space"),      # what this Mac moves with bare keys
                  "aim": ("left", "right")}
SENT_HERE = frozenset((*KEYS_SENT_HERE, "hit"))              # what is decided on this Mac from moment to moment
PLAIN_MODIFIERS = frozenset({"shift"})


class Review(Protocol):
    def allows(self, action: Action, snapshot: Snapshot | None) -> bool: ...


class Hands(Protocol):
    reader: object
    confirmer: ActionPolicy
    review: Review | None
    point_origin: list[float] | None


def goes_at_once(action: Action, snapshot: Snapshot, hands: Hands) -> bool:
    """Whether a line may run with nothing read before it: a bare key for a page, a click on what is only drawn,
    or a line whose thing this Mac moves with bare keys.

    A line with a risk, a name or a text field in its way takes the ordinary path, with every check.
    """
    if action.verb in KEYS_SENT_HERE:
        element, origin = snapshot.get(action.target), getattr(hands, "point_origin", None)
        place = place_of(action, element, origin) if action.start else place_across(action.points[0][0], element, origin)
        return place is not None and all(goes_at_once(Action("key", text=key), snapshot, hands) for key in KEYS_SENT_HERE[action.verb])
    if action.verb == "hit":
        return _may_hit(action, snapshot, hands)
    if strictness.is_strict():
        return False
    if snapshot.binding is None or snapshot.dialog or snapshot.scope or snapshot.context_menu:
        return False
    if not (_is_plain_key(action, snapshot) or _is_drawn_place(action, snapshot, hands)):
        return False

    is_free = classify(action, snapshot) is None and not command_target.is_target_behind(hands.reader)
    review = getattr(hands, "review", None)

    return is_free and (review is None or review.allows(action, snapshot))


def _may_hit(action: Action, snapshot: Snapshot, hands: Hands) -> bool:
    """Whether what shows up in a surface may be clicked with nothing read before each click.

    A control of the page may well be what shows up; one with a risk is left out by the line itself.
    """
    element = snapshot.get(action.target)
    if element is None or element.kind != SURFACE_KIND or getattr(hands, "confirmer", None) != "direct":
        return False
    if strictness.is_strict() or snapshot.binding is None or snapshot.dialog or snapshot.scope or snapshot.context_menu:
        return False

    review, click = getattr(hands, "review", None), Action("press", target=action.target, start=action.start)
    is_free = classify(click, snapshot) is None and not command_target.is_target_behind(hands.reader)

    return is_free and (review is None or review.allows(click, snapshot))


def place_of(action: Action, element: Element | None, origin: list[float] | None) -> ground.Point | None:
    """The point of the screen a click names, None when it falls outside the surface it names."""
    if element is None or not ground.is_frame(element.frame):
        return None

    place = ground.relative(origin if ground.is_frame(origin) else element.frame, action.start)
    is_on_it = place.is_grounded and ground.inside(element.frame, place.point)

    return place.point if is_on_it else None


def place_across(x: float, element: Element | None, origin: list[float] | None) -> ground.Point | None:
    """The point of the screen half way down a surface that a line names only the x of, None when it is beside it."""
    if element is None or not ground.is_frame(element.frame):
        return None

    left, top, _, height = element.frame
    place = (origin[0] if ground.is_frame(origin) else left) + x, top + height / 2

    return place if ground.inside(element.frame, place) else None


def _is_plain_key(action: Action, snapshot: Snapshot) -> bool:
    if action.verb != "key" or action.target is not None or action.kind:
        return False
    if any(element.focused and controlaction.is_text_input(element) for element in snapshot.elements):
        return False

    *modifiers, _ = normalized_keys(action.text or "").split("+")

    return PLAIN_MODIFIERS.issuperset(modifiers)


def _is_drawn_place(action: Action, snapshot: Snapshot, hands: Hands) -> bool:
    if action.verb not in CLICKS or action.start is None or getattr(hands, "confirmer", None) != "direct":
        return False

    element = snapshot.get(action.target)
    place = place_of(action, element, getattr(hands, "point_origin", None))

    return (place is not None and element.kind == SURFACE_KIND
            and not any(_is_at(other, place) for other in snapshot.elements if other.kind != SURFACE_KIND))


def _is_at(element: Element, place: ground.Point) -> bool:
    is_shown = not element.offscreen and element.kind != "menu"
    return is_shown and ground.is_frame(element.frame) and ground.inside(element.frame, place)
