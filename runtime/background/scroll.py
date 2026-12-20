from __future__ import annotations

from . import verify
from .schema import Delivery, Ports, Request

SCROLL_TO_VISIBLE = "AXScrollToVisible"
PLACE_ATTRIBUTES = ("AXPosition", "AXSize")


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


def _place(accessibility, handle) -> tuple:
    attributes = accessibility.attrs(handle, PLACE_ATTRIBUTES) or {}
    return tuple((name, str(attributes.get(name))) for name in PLACE_ATTRIBUTES)


def _perform(accessibility, handle) -> int:
    try:
        answer = accessibility.AS.AXUIElementPerformAction(handle, SCROLL_TO_VISIBLE)
    except Exception:  # An app that refuses the action leaves the page for the wheel strategy.
        return -1

    return answer[0] if isinstance(answer, tuple) else answer
