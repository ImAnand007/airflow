from __future__ import annotations

from ..backgroundedit import action_names
from . import verify
from .schema import Delivery, Ports, Request

CANNOT_COMPLETE = -25204
INVALID_ELEMENT = -25202
ACTION_UNSUPPORTED = -25206
PRESS_ACTIONS = ("AXPress", "AXShowMenu", "AXPick", "AXConfirm", "AXCancel", "AXIncrement", "AXDecrement")


class Press:
    name = "ax-press"

    def attempt(self, request: Request, ports: Ports) -> Delivery | None:
        """Press the control through its own accessibility action and read the result back."""
        handle = request.handle
        if handle is None:
            return None

        accessibility = ports.accessibility
        before = verify.signature(accessibility, handle)
        window_before = verify.window_signature(accessibility, request.target.window)
        error = _perform(accessibility, handle, _chosen_action(accessibility, handle))
        if error == ACTION_UNSUPPORTED:
            return None
        if error == CANNOT_COMPLETE:
            return Delivery(self.name, True, "sent; the app did not answer in time")
        if error == INVALID_ELEMENT:
            return Delivery(self.name, True, "the element is gone")
        if error != 0:
            return Delivery(self.name, False, f"the press failed ({error})")
        if not verify.until(ports, lambda: _changed(accessibility, request, before, window_before)):
            return Delivery(self.name, False, "the press could not be verified")

        return Delivery(self.name, True)


def _chosen_action(accessibility, handle) -> str:
    advertised = action_names(accessibility, handle)
    if not advertised:
        return "AXPress"

    return next((name for name in PRESS_ACTIONS if name in advertised), "AXPress")


def _perform(accessibility, handle, action: str) -> int:
    try:
        answer = accessibility.AS.AXUIElementPerformAction(handle, action)
    except Exception:  # A native failure leaves the outcome unknown; the next strategy is tried.
        return ACTION_UNSUPPORTED

    return answer[0] if isinstance(answer, tuple) else answer


def _changed(accessibility, request: Request, before: tuple, window_before: tuple) -> bool:
    if accessibility.attr_raw(request.handle, "AXRole") is None:
        return True
    if verify.window_signature(accessibility, request.target.window) != window_before:
        return True

    return verify.signature(accessibility, request.handle) != before
