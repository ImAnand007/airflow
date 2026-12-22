from __future__ import annotations

from collections.abc import Callable

from .. import capabilities
from .. import target as command_target
from .. import targetwindow
from ..effects import Effect
from ..result import DONE, FAILED, STOPPED, Result
from . import refusals
from .keys import PidEvents
from .press import Press
from .schema import Control, Delivery, Ports, Reader, Request, Strategy, stopped_delivery
from .scroll import PAGE_DID_NOT_MOVE, Paging, Scroll
from .typing import Typing

STRATEGIES: dict[capabilities.BackgroundOperation, tuple[Strategy, ...]] = {
    capabilities.BackgroundOperation.PRESS_CONTROL: (Press(), PidEvents()),
    capabilities.BackgroundOperation.TYPE_TEXT: (Typing(), PidEvents()),
    capabilities.BackgroundOperation.SCROLL: (Scroll(), Paging(), PidEvents()),
    capabilities.BackgroundOperation.KEY_COMBO: (PidEvents(),),
}


def target_of(reader: Reader) -> command_target.Target | None:
    """The process an action acts on: the pinned target when it is behind another app, else the app
    in front for the session stream, or None when there is nothing to address."""
    pinned = command_target.current()
    if pinned is not None:
        if not pinned.is_alive(reader) or not command_target.is_target_behind(reader):
            return None

        return pinned.with_window(reader)

    front = command_target.actual_front(reader)
    if not front or not front.get("pid"):
        return None

    pid = int(front["pid"])
    window, number = targetwindow.window_of(reader, pid)
    return command_target.Target(pid=pid, bundle_id=str(front.get("bundle_id") or ""),
                                 path=str(front.get("path") or ""), name=str(front.get("name") or ""),
                                 window=window, window_number=number)


def press_request(reader: Reader, control: Control | None,
                  is_at_point: Callable[[float, float], bool]) -> Request | None:
    """The delivery of a press on one control, or None when there is nothing to press.

    Args:
        reader: The screen reader the target is looked up through.
        control: The control to press, with its handle and the frame it was read at.
        is_at_point: Whether the control is what the app shows at a point of the screen right now.
    """
    target, handle = target_of(reader), _handle(control)
    if target is None or handle is None:
        return None

    return Request(target=target, operation=capabilities.BackgroundOperation.PRESS_CONTROL,
                   handle=handle, frame=_frame(control), is_at_point=is_at_point)


def typing_request(reader: Reader, control: Control | None, text: str | None) -> Request | None:
    """The delivery of a text insertion into one control, or None when there is nothing to type."""
    target = target_of(reader)
    if target is None or not text:
        return None

    return Request(target=target, operation=capabilities.BackgroundOperation.TYPE_TEXT,
                   handle=_handle(control), text=text)


def scroll_request(reader: Reader, control: Control | None, direction: str = "") -> Request | None:
    """The delivery of a scroll: an element brought into view, or a wheel turn for the process."""
    target = target_of(reader)
    if target is None:
        return None

    return Request(target=target, operation=capabilities.BackgroundOperation.SCROLL,
                   handle=_handle(control), direction=direction)


def key_request(reader: Reader, combo: str | None) -> Request | None:
    """The delivery of one key combo to the process, or None when there is no combo."""
    target = target_of(reader)
    if target is None or not combo:
        return None

    return Request(target=target, operation=capabilities.BackgroundOperation.KEY_COMBO, combo=combo)


def deliver(request: Request, ports: Ports) -> Delivery:
    """Deliver inside the target process, trying the strategies that work for the operation once."""
    if ports.should_stop():
        return stopped_delivery("none")
    refusal = refusals.check(request.combo or "")
    if refusal is not None:
        return refusal

    last = Delivery(via="none", ok=False, detail="no strategy applies to this operation",
                    effect=Effect.REJECTED)
    for strategy in STRATEGIES.get(request.operation, ()):
        if capabilities.was_unverified(request.bundle_id, request.operation, strategy.name):
            continue
        outcome = strategy.attempt(request, ports)
        if outcome is not None and outcome.is_stopped:
            return outcome
        if ports.should_stop():
            return stopped_delivery(outcome.via if outcome is not None else strategy.name)
        if outcome is None:
            continue
        if outcome.ok:
            return outcome
        # The target itself is gone: nothing left can act on it, and a click at the frame it used
        # to occupy would hit whatever took its place.
        if outcome.target_gone:
            return outcome
        # Paging keys that were read back as not moving the page leave the wheel as the verified
        # fallback; any other final delivery is the whole answer and runs no further strategy.
        if outcome.is_final and not (isinstance(strategy, Paging) and outcome.detail == PAGE_DID_NOT_MOVE):
            return outcome
        # Remembering a final delivery as unsupported would make the next attempt skip the strategy.
        if not outcome.is_final:
            capabilities.mark_unverified(request.bundle_id, request.operation, strategy.name)
        last = outcome

    return last


def as_result(delivery: Delivery, line: str) -> Result | None:
    """The result for a delivery, or None when nothing worked so the caller falls back."""
    effect = delivery.effect
    if delivery.is_stopped:
        return Result(STOPPED, line, delivery.detail, effect=Effect.STOPPED)
    if delivery.is_final:
        return Result(DONE if delivery.ok else FAILED, line, delivery.detail, effect=effect)

    if delivery.ok and delivery.detail:
        return Result(DONE, line, f"via {delivery.via}", effect=effect)
    if delivery.ok and delivery.verified:
        return Result(DONE, line, f"via {delivery.via} (read back)", effect=effect)
    if delivery.ok:
        return Result(DONE, line, f"via {delivery.via}", effect=effect)
    if delivery.via == "refused":
        return Result(FAILED, line, delivery.detail, effect=effect)

    return None


def _handle(control: Control | None) -> object | None:
    return None if control is None else control.handle


def _frame(control: Control | None) -> tuple[float, float, float, float] | None:
    frame = control.frame if control is not None else None
    if not frame or len(frame) < 4:
        return None

    return (float(frame[0]), float(frame[1]), float(frame[2]), float(frame[3]))
