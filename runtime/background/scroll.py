from __future__ import annotations

from ..scroll import direction_delta
from . import verify
from .press import ACCEPTED
from .schema import Delivery, Ports, Request

SCROLL_TO_VISIBLE = "AXScrollToVisible"
PLACE_ATTRIBUTES = ("AXPosition", "AXSize")
WHEEL = "pid-wheel"
WHEEL_NOT_SENT = "the wheel was not sent"
PAGE_DID_NOT_MOVE = "the page did not move"
READ_BACK_IN_SECONDS = 0.3
EDGE_NAMES = {"up": "top", "top": "top", "down": "bottom", "bottom": "bottom"}


class Scroll:
    name = "ax-scroll"

    def attempt(self, request: Request, ports: Ports) -> Delivery | None:
        """Bring one element into view through its own accessibility action, then read it back."""
        handle = request.handle
        if handle is None:
            return None

        accessibility = ports.accessibility
        before = _place(accessibility, handle)
        error = _perform(accessibility, handle)
        if error != 0:
            return None
        if not verify.until(ports, lambda: _place(accessibility, handle) != before):
            return Delivery(self.name, False, "the element did not move into view")

        return Delivery(self.name, True, "scrolled into view")


def deliver_wheel(request: Request, ports: Ports) -> Delivery | None:
    """Turn the wheel for one direction inside the target process, and read the page back."""
    events = ports.events
    if events is None:
        return None

    before = verify.scroll_position(ports.accessibility, request.target.window)
    delta = direction_delta(request.direction, events.screen_height())
    if not events.wheel(delta, request.pid):
        return Delivery(WHEEL, False, WHEEL_NOT_SENT, is_final=True)

    if before is None:
        return Delivery(WHEEL, True, ACCEPTED, is_final=True)
    if verify.moved(before, _settled_position(ports, request, before)):
        return Delivery(WHEEL, True)

    return _unmoved(request, before)


def _settled_position(ports: Ports, request: Request, before: verify.Position) -> verify.Position | None:
    verify.until(ports, lambda: verify.scroll_position(ports.accessibility, request.target.window) != before,
                 READ_BACK_IN_SECONDS)

    return verify.scroll_position(ports.accessibility, request.target.window)


def _unmoved(request: Request, before: verify.Position) -> Delivery:
    if verify.at_edge(before, request.direction):
        return Delivery(WHEEL, True, f"already at the {EDGE_NAMES[request.direction]}", is_final=True)

    return Delivery(WHEEL, False, PAGE_DID_NOT_MOVE, is_final=True)


def _place(accessibility, handle) -> tuple:
    attributes = accessibility.attrs(handle, PLACE_ATTRIBUTES) or {}
    return tuple((name, str(attributes.get(name))) for name in PLACE_ATTRIBUTES)


def _perform(accessibility, handle) -> int:
    try:
        answer = accessibility.AS.AXUIElementPerformAction(handle, SCROLL_TO_VISIBLE)
    except Exception:  # An app that refuses the action leaves the page for the wheel strategy.
        return -1

    return answer[0] if isinstance(answer, tuple) else answer
