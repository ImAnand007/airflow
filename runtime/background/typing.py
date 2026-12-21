from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ..effects import Effect, insertion_effect, replacement_effect
from . import verify
from .press import ACCEPTED, CANNOT_COMPLETE, TARGET_GONE
from .schema import Accessibility, Delivery, Ports, Request, stopped_delivery
from .text import read_text_state

SELECTED_TEXT_ATTRIBUTE = "AXSelectedText"
VALUE_ATTRIBUTE = "AXValue"
VIA_VALUE = "ax-value"


@dataclass(frozen=True)
class TextControl:
    accessibility: Accessibility
    handle: object


class Typing:
    name = "ax-insert"

    def attempt(self, request: Request, ports: Ports) -> Delivery | None:
        """Insert text at the caret, then replace the whole value when the selection covers it."""
        handle = request.handle
        if handle is None or not request.text:
            return None

        control = TextControl(ports.accessibility, handle)
        if not verify.holds_text(control.accessibility, control.handle):
            return None
        if ports.should_stop():
            return stopped_delivery(Typing.name)
        if read_text_state(control.accessibility, control.handle).is_stale:
            return _gone(Typing.name)
        if ports.should_stop():
            return stopped_delivery(Typing.name)

        _focus(control, ports.should_stop)
        if ports.should_stop():
            return stopped_delivery(Typing.name)

        inserted = _insert(control, request.text, ports)
        if inserted is not None:
            return inserted
        if ports.should_stop():
            return stopped_delivery(Typing.name)

        return _replace_whole(control, request.text, ports)


def _insert(control: TextControl, text: str, ports: Ports) -> Delivery | None:
    if ports.should_stop():
        return stopped_delivery(Typing.name)
    before = read_text_state(control.accessibility, control.handle)
    if before.is_stale:
        return _gone(Typing.name)
    if ports.should_stop():
        return stopped_delivery(Typing.name)

    error = _write(control, SELECTED_TEXT_ATTRIBUTE, text)
    if _is_uncertain(error):
        return Delivery(Typing.name, True, ACCEPTED, is_final=True, effect=Effect.UNCERTAIN)
    if error != 0:
        return None

    read_back = verify.TextReadBack(control.accessibility, control.handle,
                                    lambda after: insertion_effect(before, after, text))
    return verify.deliver_text(ports, read_back, Typing.name)


def _replace_whole(control: TextControl, text: str, ports: Ports) -> Delivery | None:
    if ports.should_stop():
        return stopped_delivery(VIA_VALUE)

    before = read_text_state(control.accessibility, control.handle)
    if before.is_stale:
        return _gone(VIA_VALUE)
    if ports.should_stop():
        return stopped_delivery(VIA_VALUE)
    if not verify.selection_covers_whole(control.accessibility, control.handle):
        return None
    if ports.should_stop():
        return stopped_delivery(VIA_VALUE)

    error = _write(control, VALUE_ATTRIBUTE, text)
    if _is_uncertain(error):
        return Delivery(VIA_VALUE, True, ACCEPTED, is_final=True, effect=Effect.UNCERTAIN)
    if error != 0:
        return None

    read_back = verify.TextReadBack(control.accessibility, control.handle,
                                    lambda after: replacement_effect(before, after, text))
    return verify.deliver_text(ports, read_back, VIA_VALUE)


def _gone(via: str) -> Delivery:
    return Delivery(via, False, TARGET_GONE, is_final=True, target_gone=True, effect=Effect.REJECTED)


def _write(control: TextControl, attribute: str, text: str) -> object:
    try:
        return control.accessibility.set_attr(control.handle, attribute, text)
    except Exception:  # A write that raised may already have reached the field.
        return CANNOT_COMPLETE


def _is_uncertain(error: object) -> bool:
    return error == CANNOT_COMPLETE or not isinstance(error, int)


def _focus(control: TextControl, should_stop: Callable[[], bool]) -> None:
    try:
        if should_stop():
            return
        if control.accessibility.attr(control.handle, "AXFocused") in (True, 1, "1"):
            return
        if should_stop():
            return
        control.accessibility.set_attr(control.handle, "AXFocused", True)
    except Exception:  # Focusing in another window is a hint; a refusal never fails the delivery.
        return
