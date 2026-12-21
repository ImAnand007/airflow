from __future__ import annotations

from collections.abc import Callable

from ..effects import Effect
from ..scroll import WHEEL_STEP_PX, direction_delta
from . import verify
from .schema import Accessibility, Delivery, Ports, Request, stopped_delivery

SCROLL_TO_VISIBLE = "AXScrollToVisible"
PLACE_ATTRIBUTES = ("AXPosition", "AXSize")
PAGING = "pid-page"
WHEEL = "pid-wheel"
# The keys a page moves by, named once: a page moves a screenful with the paging keys and to an
# end with Home or End, and those are the only keys an app acts on without focus.
PAGING_KEYS = {"down": "pagedown", "up": "pageup", "top": "home", "bottom": "end"}
KEYS_NOT_SENT = "the keys were not sent"
WHEEL_NOT_SENT = "the wheel was not sent"
PAGE_DID_NOT_MOVE = "the page did not move"
SCROLL_UNCONFIRMED = "the scroll could not be confirmed"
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
        if ports.should_stop():
            return stopped_delivery(self.name)
        error = _perform(accessibility, handle)
        if error != 0:
            return None
        if before is None:
            return Delivery(self.name, False, SCROLL_UNCONFIRMED, is_final=True, effect=Effect.UNCERTAIN)
        if not verify.until(ports, lambda: _moved(accessibility, handle, before)):
            if ports.should_stop():
                return stopped_delivery(self.name)
            if _place(accessibility, handle) is None:
                return Delivery(self.name, False, SCROLL_UNCONFIRMED, is_final=True, effect=Effect.UNCERTAIN)
            return Delivery(self.name, False, "the element did not move into view", effect=Effect.UNCHANGED)

        return Delivery(self.name, True, "scrolled into view", effect=Effect.VERIFIED)


class Paging:
    name = PAGING

    def attempt(self, request: Request, ports: Ports) -> Delivery | None:
        """Move the page with the paging keys posted to the target process, and read it back."""
        combo = PAGING_KEYS.get(request.direction)
        if combo is None or ports.events is None:
            return None

        before = _page_before(request, ports)
        if ports.should_stop():
            return stopped_delivery(self.name)
        if not before.is_readable:
            return Delivery(self.name, False, SCROLL_UNCONFIRMED, is_final=True, effect=Effect.UNCERTAIN)
        if not ports.events.press(combo, request.pid):
            return Delivery(self.name, False, KEYS_NOT_SENT, is_final=True, effect=Effect.REJECTED)
        if ports.should_stop():
            return stopped_delivery(self.name, SCROLL_UNCONFIRMED)

        return _page_delivery(self.name, request, ports, before)


def deliver_wheel(request: Request, ports: Ports) -> Delivery | None:
    """Turn the wheel for one direction inside the target process, and read the page back."""
    events = ports.events
    if events is None:
        return None

    before = _page_before(request, ports)
    if ports.should_stop():
        return stopped_delivery(WHEEL)
    if not before.is_readable:
        return Delivery(WHEEL, False, SCROLL_UNCONFIRMED, is_final=True, effect=Effect.UNCERTAIN)
    delta = direction_delta(request.direction, events.screen_height())
    if not events.wheel(delta, request.pid):
        return Delivery(WHEEL, False, WHEEL_NOT_SENT, is_final=True, effect=Effect.REJECTED)
    if ports.should_stop():
        return stopped_delivery(WHEEL, SCROLL_UNCONFIRMED)

    return _page_delivery(WHEEL, request, ports, before)


def wheel_in_steps(post: Callable[[float], None], dy: float,
                   should_stop: Callable[[], bool] | None = None) -> bool:
    """Turn the wheel as the small steps a long turn is clamped to, one call per step."""
    remaining = int(round(abs(dy)))
    sign = 1 if dy >= 0 else -1
    while remaining > 0:
        if should_stop is not None and should_stop():
            return False
        step = min(remaining, WHEEL_STEP_PX)
        post(sign * step)
        remaining -= step

    return True


def _page_before(request: Request, ports: Ports) -> verify.Page:
    """Where the page sits before anything is sent: a page that cannot be read is not scrolled."""
    page = verify.page_position(ports.accessibility, request.target.window, verify.SCROLL_FIRST_WALK_SECONDS)

    return page if page is not None else verify.Page()


def _page_delivery(via: str, request: Request, ports: Ports, before: verify.Page | None) -> Delivery:
    """What the read-back says about a scroll: a page that moved, an end, or nothing at all.

    A scroll gets no acknowledgement from the app, so a delivery without a readable page on both
    sides of it is never believed: it fails, and the failure is the whole answer for the scroll.
    """
    if before is None or not before.is_readable:
        return Delivery(via, False, SCROLL_UNCONFIRMED, is_final=True, effect=Effect.UNCERTAIN)

    after = _settled_page(ports, request, before)
    if ports.should_stop():
        return stopped_delivery(via, SCROLL_UNCONFIRMED)
    if after is None or not after.is_readable:
        return Delivery(via, False, SCROLL_UNCONFIRMED, is_final=True, effect=Effect.UNCERTAIN)
    if verify.page_moved(before, after):
        return Delivery(via, True, effect=Effect.VERIFIED)
    if before.position is not None and verify.at_edge(before.position, request.direction):
        return Delivery(via, True, f"already at the {EDGE_NAMES[request.direction]}", is_final=True,
                        effect=Effect.UNCHANGED)

    return Delivery(via, False, PAGE_DID_NOT_MOVE, is_final=True, effect=Effect.UNCHANGED)


def _settled_page(ports: Ports, request: Request, before: verify.Page) -> verify.Page | None:
    window = request.target.window
    has_moved = lambda: verify.page_moved(before, verify.page_position(ports.accessibility, window))
    verify.until(ports, has_moved, READ_BACK_IN_SECONDS)
    if ports.should_stop():
        return None

    return verify.page_position(ports.accessibility, window)


def _moved(accessibility: Accessibility, handle: object, before: tuple) -> bool:
    after = _place(accessibility, handle)

    return after is not None and after != before


def _place(accessibility: Accessibility, handle: object) -> tuple[tuple[str, str], ...] | None:
    try:
        attributes = accessibility.attrs(handle, PLACE_ATTRIBUTES) or {}
    except Exception:  # A place that cannot be read is not one a scroll can be verified from.
        return None
    if any(attributes.get(name) is None for name in PLACE_ATTRIBUTES):
        return None

    return tuple((name, str(attributes.get(name))) for name in PLACE_ATTRIBUTES)


def _perform(accessibility: Accessibility, handle: object) -> int:
    try:
        answer = accessibility.AS.AXUIElementPerformAction(handle, SCROLL_TO_VISIBLE)
    except Exception:  # An app that refuses the action leaves the page for the wheel strategy.
        return -1

    return answer[0] if isinstance(answer, tuple) else answer
