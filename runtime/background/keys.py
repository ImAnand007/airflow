from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

from ..capabilities import BackgroundOperation
from ..effects import Effect, TextState, insertion_effect, replacement_effect
from ..livefield import TEXT_FIELD_CHUNK, LiveFieldHost, typing_chunk
from . import refusals, verify
from .press import ACCEPTED, TARGET_GONE
from .schema import Delivery, Ports, Request, stopped_delivery
from .scroll import deliver_wheel, wheel_in_steps
from .text import read_text_state

UNREADABLE_ROLE = object()
SELECT_ALL = "cmd+a"


@dataclass(frozen=True)
class TypingReadBack:
    handle: object | None
    before: TextState


class PidEvents:
    name = "pid-events"

    def attempt(self, request: Request, ports: Ports) -> Delivery | None:
        """Send keys, a click at a window point or a wheel turn to the process only."""
        if ports.events is None:
            return None
        if request.operation is BackgroundOperation.KEY_COMBO:
            return _send_keys(request, ports)
        if request.operation is BackgroundOperation.PRESS_CONTROL:
            return _click(request, ports)
        if request.operation is BackgroundOperation.TYPE_TEXT:
            return _type(request, ports)
        if request.operation is BackgroundOperation.SCROLL:
            return _wheel(request, ports)

        return None


def _send_keys(request: Request, ports: Ports) -> Delivery | None:
    refusal = refusals.check(request.combo or "")
    if refusal is not None:
        return refusal

    combo = request.combo or ""
    before = None if request.handle is None else verify.signature(ports.accessibility, request.handle)
    if ports.should_stop():
        return stopped_delivery(PidEvents.name)
    if not ports.events.press(combo, request.pid):
        return Delivery(PidEvents.name, False, "the keys were not sent", effect=Effect.REJECTED)
    if ports.should_stop():
        return stopped_delivery(PidEvents.name)
    if before is None:
        return Delivery(PidEvents.name, True, ACCEPTED, effect=Effect.UNCERTAIN)

    changed = verify.until(ports, lambda: _signature_changed(ports, request.handle, before))
    if changed:
        return Delivery(PidEvents.name, True, effect=Effect.VERIFIED)
    if ports.should_stop():
        return stopped_delivery(PidEvents.name)

    return Delivery(PidEvents.name, True, ACCEPTED, is_final=True, effect=Effect.UNCERTAIN)


def _click(request: Request, ports: Ports) -> Delivery | None:
    frame = request.frame
    if frame is None or frame[2] <= 0 or frame[3] <= 0:
        return None
    if _is_gone(ports.accessibility, request.handle):
        return _gone()

    before = verify.signature(ports.accessibility, request.handle)
    window_before = verify.window_signature(ports.accessibility, request.target.window)
    x, y = frame[0] + frame[2] / 2, frame[1] + frame[3] / 2
    # A control that moved, is covered or is scrolled out of view is left to the caller, which reveals it.
    if not request.is_at_point(x, y):
        return None
    if ports.should_stop():
        return stopped_delivery(PidEvents.name)
    if not ports.events.click(x, y, request.pid):
        return Delivery(PidEvents.name, False, "the click was not sent", effect=Effect.REJECTED)
    if ports.should_stop():
        return stopped_delivery(PidEvents.name)

    if verify.until(ports, lambda: _clicked(ports, request, before, window_before)):
        return Delivery(PidEvents.name, True, effect=Effect.VERIFIED)
    if ports.should_stop():
        return stopped_delivery(PidEvents.name)

    return Delivery(PidEvents.name, True, ACCEPTED, is_final=True, effect=Effect.UNCERTAIN)


def _clicked(ports: Ports, request: Request, before: tuple, window_before: tuple) -> bool:
    if _role_is_missing(ports.accessibility, request.handle):
        return True
    if _window_changed(ports, request.target.window, window_before):
        return True

    return _signature_changed(ports, request.handle, before)


def _window_changed(ports: Ports, window: object | None, window_before: tuple) -> bool:
    try:
        return verify.window_signature(ports.accessibility, window) != window_before
    except Exception:  # A failed read-back is uncertainty, never a verified change.
        return False


def _signature_changed(ports: Ports, handle: object, before: tuple) -> bool:
    try:
        return verify.signature(ports.accessibility, handle) != before
    except Exception:  # A failed read-back is uncertainty, never a verified change.
        return False


def _type(request: Request, ports: Ports) -> Delivery | None:
    text = request.text or ""
    if not text:
        return None
    if _is_gone(ports.accessibility, request.handle):
        return _gone()
    if ports.should_stop():
        return stopped_delivery(PidEvents.name)

    before = TextState() if request.handle is None else read_text_state(ports.accessibility, request.handle)
    if request.handle is not None and before.is_stale:
        return _gone()
    if ports.should_stop():
        return stopped_delivery(PidEvents.name)

    try:
        is_ready = not request.replaces_value or ports.events.press(SELECT_ALL, request.pid)
        posted = is_ready and ports.events.type_text(text, request.pid)
    except Exception:  # A posting call that raised may already have partially typed the text.
        posted = False
    if ports.should_stop():
        return stopped_delivery(PidEvents.name)
    if not posted:
        return _failed_pid_typing(ports, request, TypingReadBack(request.handle, before))
    if request.handle is None:
        return Delivery(PidEvents.name, True, ACCEPTED, effect=Effect.UNCERTAIN)

    read_back = verify.TextReadBack(ports.accessibility, request.handle,
                                    lambda after: _typed_effect(request, before, after))
    return verify.deliver_text(ports, read_back, PidEvents.name)


def _typed_effect(request: Request, before: TextState, after: TextState) -> Effect:
    classify = replacement_effect if request.replaces_value else insertion_effect

    return classify(before, after, request.text or "")


def _failed_pid_typing(ports: Ports, request: Request, state: TypingReadBack) -> Delivery:
    if state.handle is None:
        return Delivery(PidEvents.name, False, "text delivery failed", is_final=True, effect=Effect.UNCERTAIN)

    read_back = verify.TextReadBack(ports.accessibility, state.handle,
                                    lambda after: _typed_effect(request, state.before, after))
    effect = read_back.current_effect()
    if effect is Effect.VERIFIED:
        return Delivery(PidEvents.name, True, effect=effect)

    return Delivery(PidEvents.name, False, "the text was not typed", is_final=True, effect=effect)


def _role_of(accessibility, handle: object) -> object:
    if handle is None:
        return UNREADABLE_ROLE
    try:
        return accessibility.attr_raw(handle, "AXRole")
    except Exception:  # A role that cannot be read is not safe to act on.
        return UNREADABLE_ROLE


def _is_gone(accessibility, handle: object) -> bool:
    """Whether acting on the handle is unsafe: its role is absent or unreadable."""
    if handle is None:
        return False
    role = _role_of(accessibility, handle)

    return role is None or role is UNREADABLE_ROLE


def _role_is_missing(accessibility, handle: object) -> bool:
    """Whether the element is observably gone; a failed read is not evidence it vanished."""
    if handle is None:
        return False

    return _role_of(accessibility, handle) is None


def _gone() -> Delivery:
    return Delivery(PidEvents.name, False, TARGET_GONE, is_final=True, target_gone=True, effect=Effect.REJECTED)


def _wheel(request: Request, ports: Ports) -> Delivery | None:
    if not request.direction:
        return None

    return deliver_wheel(request, ports)


class PidBridge:
    def __init__(self, should_stop: Callable[[], bool] | None = None,
                 typing_chunk: Callable[[], int] | None = None) -> None:
        """Create the bridge with the stop its deliveries must honor and how many characters a key event carries."""
        self._should_stop = should_stop
        self._typing_chunk = typing_chunk or (lambda: TEXT_FIELD_CHUNK)

    @classmethod
    def for_executor(cls, executor: LiveFieldHost) -> PidBridge:
        """Create the bridge an executor delivers through."""
        return cls(executor.stop.is_set, partial(typing_chunk, executor))

    def _is_stopped(self) -> bool:
        return self._should_stop is not None and self._should_stop()

    def press(self, combo: str, pid: int) -> bool:
        """Press a key combo for one process only, never the session stream."""
        from .. import keys
        if keys.is_hardware_app():
            return False

        return keys.press(combo, should_stop=self._should_stop, pid=pid) is not False

    def type_text(self, text: str, pid: int) -> bool:
        """Type text for one process only."""
        from .. import keys
        return keys.type_text(text, chunk=self._typing_chunk(), should_stop=self._should_stop, pid=pid) is not False

    def click(self, x: float, y: float, pid: int, count: int = 1, button: str = "left") -> bool:
        """Click at a window point for one process only, never the session stream."""
        if self._is_stopped():
            return False
        from ..host import events
        clicks = count if count > 1 else None
        events.send_mouse(events.MouseEvent("down", x, y, button, clicks), pid)
        if self._is_stopped():
            events.send_mouse(events.MouseEvent("up", x, y, button, clicks), pid)
            return False
        events.send_mouse(events.MouseEvent("up", x, y, button, clicks), pid)

        return True

    def wheel(self, dy: float, pid: int) -> bool:
        """Turn the wheel for one process only, in small steps, never the session stream."""
        if self._is_stopped():
            return False
        import Quartz
        from ..host import events
        create = Quartz.CGEventCreateScrollWheelEvent

        def post(step: float) -> None:
            event = create(None, Quartz.kCGScrollEventUnitPixel, 1, step)
            Quartz.CGEventSetFlags(event, 0)
            events.post(event, pid)

        return wheel_in_steps(post, dy, self._should_stop)

    def screen_height(self) -> float:
        """The height of the main screen in points, for the distance of a scroll."""
        import Quartz
        return float(Quartz.CGDisplayBounds(Quartz.CGMainDisplayID()).size.height)
