from __future__ import annotations

from . import verify
from .press import ACCEPTED, CANNOT_COMPLETE
from .schema import Delivery, Ports, Request, stopped_delivery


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
        if ports.should_stop():
            return stopped_delivery(Typing.name)

        return _replace_whole(accessibility, handle, request.text, ports)


def _insert(accessibility, handle, text: str, ports: Ports) -> Delivery | None:
    error = _write(accessibility, handle, "AXSelectedText", text)
    if _is_uncertain(error):
        return Delivery(Typing.name, True, ACCEPTED, is_final=True)
    if error != 0:
        return None
    if verify.until(ports, lambda: verify.contains_text(accessibility, handle, text)):
        return Delivery(Typing.name, True)
    if ports.should_stop():
        return stopped_delivery(Typing.name)

    return Delivery(Typing.name, True, ACCEPTED, is_final=True)


def _replace_whole(accessibility, handle, text: str, ports: Ports) -> Delivery | None:
    if ports.should_stop():
        return stopped_delivery("ax-value")
    if not verify.selection_covers_whole(accessibility, handle):
        return None
    error = _write(accessibility, handle, "AXValue", text)
    if _is_uncertain(error):
        return Delivery("ax-value", True, ACCEPTED, is_final=True)
    if error != 0:
        return None
    if verify.until(ports, lambda: verify.value_is(accessibility, handle, text)):
        return Delivery("ax-value", True)
    if ports.should_stop():
        return stopped_delivery("ax-value")

    return Delivery("ax-value", True, ACCEPTED, is_final=True)


def _write(accessibility, handle, attribute: str, text: str) -> object:
    try:
        return accessibility.set_attr(handle, attribute, text)
    except Exception:  # A write that raised may already have reached the field.
        return CANNOT_COMPLETE


def _is_uncertain(error: object) -> bool:
    return error == CANNOT_COMPLETE or not isinstance(error, int)


def _focus(accessibility, handle) -> None:
    try:
        if accessibility.attr(handle, "AXFocused") in (True, 1, "1"):
            return
        accessibility.set_attr(handle, "AXFocused", True)
    except Exception:  # Focusing in another window is a hint; a refusal never fails the delivery.
        return
