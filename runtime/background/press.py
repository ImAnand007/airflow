from __future__ import annotations

from ..backgroundedit import action_names
from ..controls import CHOICE_ROLES
from ..effects import Effect
from . import verify
from .schema import ACCEPTED as ACCEPTED
from .schema import Delivery, Ports, Request, stopped_delivery

CANNOT_COMPLETE = -25204
ATTRIBUTE_UNSUPPORTED = -25205           # some buttons answer it after doing their work
INVALID_ELEMENT = -25202
ACTION_UNSUPPORTED = -25206
PRESS_ACTION = "AXPress"
MENU_ACTION = "AXShowMenu"
PRESS_ACTIONS = (PRESS_ACTION, "AXPick", "AXConfirm", "AXCancel", "AXIncrement", "AXDecrement")
# How long a press waits for a change it can read back. The app already accepted the action, so
# this only tells a verified press from an accepted one; the task loop checks the effect itself.
READ_BACK_IN_SECONDS = 0.15
TARGET_GONE = "the element is gone"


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
        if ports.should_stop():
            return stopped_delivery(self.name)
        chosen = _chosen_action(accessibility, handle)
        if ports.should_stop():
            return stopped_delivery(self.name)
        if chosen is None:
            return None
        error = _perform(accessibility, handle, chosen)
        if error is None:
            return Delivery(self.name, True, ACCEPTED, is_final=True, effect=Effect.UNCERTAIN)
        if error == ACTION_UNSUPPORTED:
            return None
        if error in (CANNOT_COMPLETE, ATTRIBUTE_UNSUPPORTED):
            return Delivery(self.name, True, "sent; the app did not confirm it", is_final=True,
                            effect=Effect.UNCERTAIN)
        if error == INVALID_ELEMENT:
            return Delivery(self.name, False, TARGET_GONE, is_final=True, target_gone=True,
                            effect=Effect.REJECTED)
        if error != 0:
            return Delivery(self.name, False, f"the press failed ({error})", effect=Effect.REJECTED)
        if not verify.until(ports, lambda: _changed(accessibility, request, before, window_before),
                            READ_BACK_IN_SECONDS):
            if ports.should_stop():
                return stopped_delivery(self.name)
            # A second strategy here would press again: a selection made by this press would be undone.
            return Delivery(self.name, True, ACCEPTED, effect=Effect.UNCERTAIN)

        return Delivery(self.name, True, effect=Effect.VERIFIED)


def _chosen_action(accessibility, handle) -> str | None:
    advertised = action_names(accessibility, handle)
    if MENU_ACTION in advertised and PRESS_ACTION not in advertised:
        # The menu of a list of choices is what a press shows. Any other control shows its context menu,
        # and what else it offers is no press either: a text field would confirm what it holds.
        return MENU_ACTION if accessibility.attr_raw(handle, "AXRole") in CHOICE_ROLES else None

    return next((name for name in PRESS_ACTIONS if name in advertised), PRESS_ACTION)


def _perform(accessibility, handle, action: str) -> int | None:
    try:
        answer = accessibility.AS.AXUIElementPerformAction(handle, action)
    except Exception:  # A raised native call may already have performed the action.
        return None

    return answer[0] if isinstance(answer, tuple) else answer


def _changed(accessibility, request: Request, before: tuple, window_before: tuple) -> bool:
    if accessibility.attr_raw(request.handle, "AXRole") is None:
        return True
    if verify.window_signature(accessibility, request.target.window) != window_before:
        return True

    return verify.signature(accessibility, request.handle) != before
