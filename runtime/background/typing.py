from __future__ import annotations

from ..effects import Effect, insertion_effect, replacement_effect
from . import verify
from .press import ACCEPTED, CANNOT_COMPLETE, TARGET_GONE
from .schema import Delivery, Ports, Request, stopped_delivery
from .text import read_text_state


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
        if read_text_state(accessibility, handle).is_stale:
            return _gone(Typing.name)

        _focus(accessibility, handle)
        inserted = _insert(accessibility, handle, request.text, ports)
        if inserted is not None:
            return inserted
        if ports.should_stop():
            return stopped_delivery(Typing.name)

        return _replace_whole(accessibility, handle, request.text, ports)


def _insert(accessibility, handle, text: str, ports: Ports) -> Delivery | None:
    before = read_text_state(accessibility, handle)
    if before.is_stale:
        return _gone(Typing.name)

    error = _write(accessibility, handle, "AXSelectedText", text)
    if _is_uncertain(error):
        return Delivery(Typing.name, True, ACCEPTED, is_final=True, effect=Effect.UNCERTAIN)
    if error != 0:
        return None

    return _verified_insertion(accessibility, handle, before, text, ports, Typing.name)


def _verified_insertion(accessibility, handle, before, text: str, ports: Ports, via: str) -> Delivery:
    def effect_now() -> Effect:
        return insertion_effect(before, read_text_state(accessibility, handle), text)

    if verify.until(ports, lambda: effect_now() is Effect.VERIFIED):
        return Delivery(via, True, effect=Effect.VERIFIED)
    if ports.should_stop():
        return stopped_delivery(via)

    effect = effect_now()
    if effect is Effect.VERIFIED:
        return Delivery(via, True, effect=Effect.VERIFIED)

    return Delivery(via, True, ACCEPTED, is_final=True, effect=effect)


def _replace_whole(accessibility, handle, text: str, ports: Ports) -> Delivery | None:
    if ports.should_stop():
        return stopped_delivery("ax-value")

    before = read_text_state(accessibility, handle)
    if before.is_stale:
        return _gone("ax-value")
    if not verify.selection_covers_whole(accessibility, handle):
        return None

    error = _write(accessibility, handle, "AXValue", text)
    if _is_uncertain(error):
        return Delivery("ax-value", True, ACCEPTED, is_final=True, effect=Effect.UNCERTAIN)
    if error != 0:
        return None

    return _verified_replacement(accessibility, handle, before, text, ports, "ax-value")


def _verified_replacement(accessibility, handle, before, text: str, ports: Ports, via: str) -> Delivery:
    def effect_now() -> Effect:
        return replacement_effect(before, read_text_state(accessibility, handle), text)

    if verify.until(ports, lambda: effect_now() is Effect.VERIFIED):
        return Delivery(via, True, effect=Effect.VERIFIED)
    if ports.should_stop():
        return stopped_delivery(via)

    effect = effect_now()
    if effect is Effect.VERIFIED:
        return Delivery(via, True, effect=Effect.VERIFIED)

    return Delivery(via, True, ACCEPTED, is_final=True, effect=effect)


def _gone(via: str) -> Delivery:
    return Delivery(via, False, TARGET_GONE, is_final=True, target_gone=True, effect=Effect.REJECTED)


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
