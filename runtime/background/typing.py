from __future__ import annotations

from . import verify
from .press import ACCEPTED
from .schema import Delivery, Ports, Request


class Typing:
    name = "ax-insert"

    def attempt(self, request: Request, ports: Ports) -> Delivery | None:
        """Insert text at the caret, then replace the whole value when the selection covers it."""
        handle = request.handle
        if handle is None or not request.text:
            return None

        accessibility = ports.accessibility
        if not verify.holds_text(accessibility, handle):
            return None

        _focus(accessibility, handle)
        inserted = _insert(accessibility, handle, request.text, ports)
        if inserted is not None:
            return inserted

        return _replace_whole(accessibility, handle, request.text, ports)


def _insert(accessibility, handle, text: str, ports: Ports) -> Delivery | None:
    if accessibility.set_attr(handle, "AXSelectedText", text) != 0:
        return None
    if verify.until(ports, lambda: verify.contains_text(accessibility, handle, text)):
        return Delivery(Typing.name, True)

    return Delivery(Typing.name, True, ACCEPTED, is_final=True)


def _replace_whole(accessibility, handle, text: str, ports: Ports) -> Delivery | None:
    if not verify.selection_covers_whole(accessibility, handle):
        return None
    if accessibility.set_attr(handle, "AXValue", text) != 0:
        return None
    if verify.until(ports, lambda: verify.value_is(accessibility, handle, text)):
        return Delivery("ax-value", True)

    return Delivery("ax-value", True, ACCEPTED, is_final=True)


def _focus(accessibility, handle) -> None:
    try:
        if accessibility.attr(handle, "AXFocused") in (True, 1, "1"):
            return
        accessibility.set_attr(handle, "AXFocused", True)
    except Exception:  # Focusing in another window is a hint; a refusal never fails the delivery.
        return
