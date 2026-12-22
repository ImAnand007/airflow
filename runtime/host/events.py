from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Literal, NamedTuple, Protocol

from .input_mode import acting_on as acting_on, current as current_app


MAGIC = 0x63686501
MODIFIER_KEYCODES = (55, 56, 58, 59)
MEDIA = dict(playpause=16, next=17, previous=18, volumeup=0, volumedown=1, mute=7, brightnessup=2, brightnessdown=3)
MODS = {"cmd": "kCGEventFlagMaskCommand", "command": "kCGEventFlagMaskCommand",
        "shift": "kCGEventFlagMaskShift", "alt": "kCGEventFlagMaskAlternate",
        "option": "kCGEventFlagMaskAlternate", "opt": "kCGEventFlagMaskAlternate",
        "ctrl": "kCGEventFlagMaskControl", "control": "kCGEventFlagMaskControl"}

_OWNED_LOCK = threading.Lock()
_OWNED_CODES: set[int] = set()
_OWNED_MODIFIERS: set[int] = set()
_OWNED_MOUSE = False
_QUARTZ = (
    "kCGMouseButtonLeft kCGMouseButtonRight CGEventCreateMouseEvent kCGEventLeftMouseUp kCGEventRightMouseUp "
    "CGEventSetFlags CGEventMaskBit CGEventGetIntegerValueField CGEventCreateKeyboardEvent kCGEventKeyDown "
    "CGEventSetIntegerValueField kCGSessionEventTap kCGKeyboardEventKeycode kCGHeadInsertEventTap "
    "kCGEventTapOptionListenOnly kCGEventSourceUserData kCFRunLoopCommonModes CGEventTapEnable CGEventTapCreate "
    "CFRunLoopRun CFRunLoopGetCurrent CFRunLoopAddSource CFMachPortCreateRunLoopSource kCGMouseEventClickState "
    "kCGHIDEventTap kCGEventLeftMouseDown kCGEventRightMouseDown kCGEventKeyUp kCGEventFlagsChanged CGEventPost "
    "CGEventGetLocation CGEventPostToPid kCGScrollEventUnitPixel kCGKeyboardEventAutorepeat kCGEventMouseMoved "
    "kCGEventLeftMouseDragged CGMainDisplayID CGEventKeyboardSetUnicodeString CGEventGetFlags "
    "CGEventCreateScrollWheelEvent CGEventCreate CGDisplayBounds CFRunLoopStop kCGEventSourceStateHIDSystemState "
    "CGEventSourceSecondsSinceLastEventType").split()
_warm = False
_warm_lock = threading.Lock()


class Keyboard(Protocol):
    kCGEventSourceUserData: int
    kCGKeyboardEventKeycode: int

    def CGEventCreateKeyboardEvent(self, source: None, code: int, down: bool) -> object: ...
    def CGEventKeyboardSetUnicodeString(self, event: object, length: int, text: str) -> None: ...
    def CGEventSetFlags(self, event: object, flags: int) -> None: ...
    def CGEventSetIntegerValueField(self, event: object, field: int, tag: int) -> None: ...
    def CGEventGetIntegerValueField(self, event: object, field: int) -> int: ...
    def CGEventPost(self, tap: int, event: object) -> None: ...
    def CGEventPostToPid(self, pid: int, event: object) -> None: ...


class Point(Protocol):
    x: float
    y: float


class Mouse(Protocol):
    kCGMouseButtonLeft: int
    kCGMouseButtonRight: int
    kCGEventLeftMouseDown: int
    kCGEventLeftMouseUp: int
    kCGEventRightMouseDown: int
    kCGEventRightMouseUp: int
    kCGEventMouseMoved: int
    kCGEventLeftMouseDragged: int
    kCGMouseEventClickState: int
    kCGEventSourceStateHIDSystemState: int

    def CGEventCreateMouseEvent(self, source: None, kind: int, point: tuple[float, float], button: int) -> object: ...
    def CGEventCreate(self, source: None) -> object: ...
    def CGEventGetLocation(self, event: object) -> Point: ...
    def CGEventSourceSecondsSinceLastEventType(self, state: int, kind: int) -> float: ...


class Bridge(Keyboard, Mouse, Protocol):
    pass


MousePhase = Literal["move", "drag", "down", "up"]


class MouseEvent(NamedTuple):
    phase: MousePhase
    x: float
    y: float
    button: str = "left"
    click_count: int | None = None


_keyboard: Bridge | None = None
_pause: Callable[[float], None] | None = None


def use_keyboard(keyboard: Bridge | None, pause: Callable[[float], None] | None = None) -> None:
    """Select the keyboard bridge and clock, or restore system defaults."""
    global _keyboard, _pause
    _keyboard, _pause = keyboard, pause


def pause(seconds: float) -> None:
    """Pace keyboard events with the selected clock."""
    (_pause or time.sleep)(seconds)


def _bridge() -> Bridge:
    if _keyboard is not None:
        return _keyboard

    import Quartz

    return Quartz


def warm() -> None:
    """Resolve lazy bridge names before the watcher threads race on first use."""
    global _warm
    with _warm_lock:
        if _warm:
            return

        try:
            bridge = _bridge()
        except ImportError:
            return

        for name in _QUARTZ:
            getattr(bridge, name, None)
        _warm = True


def is_hardware_app() -> bool:
    """Check whether the app requires hardware-level delivery."""
    from ..fast import config
    bundle_id = current_app()
    return bundle_id is not None and bundle_id in ((config().get("input") or {}).get("hardware_apps") or [])


def tap(bridge: object) -> int:
    """Use session delivery unless hardware input is required."""
    from ..fast import config
    where = "hid" if is_hardware_app() else str((config().get("input") or {}).get("tap", "session"))

    return getattr(bridge, "kCGHIDEventTap", 0) if where == "hid" else getattr(bridge, "kCGSessionEventTap", 1)


def post(event: object, pid: int | None = None, flags: int | None = 0) -> None:
    """Tag every event and set its modifiers: a new one carries those of the last combo, which adds to a selection."""
    bridge = _bridge()
    if flags is not None:
        bridge.CGEventSetFlags(event, flags)
    bridge.CGEventSetIntegerValueField(event, bridge.kCGEventSourceUserData, MAGIC)
    if pid is not None:
        bridge.CGEventPostToPid(int(pid), event)
        return

    bridge.CGEventPost(tap(bridge), event)


def is_ours(event: object) -> bool:
    """Recognize events tagged by Airflow."""
    bridge = _bridge()
    return int(bridge.CGEventGetIntegerValueField(event, bridge.kCGEventSourceUserData)) == MAGIC


def event_keycode(event: object) -> int:
    """Read the keyboard key code carried by an event."""
    bridge = _bridge()

    return int(bridge.CGEventGetIntegerValueField(event, bridge.kCGKeyboardEventKeycode))


def event_location(event: object) -> tuple[float, float]:
    """Read the pointer location carried by an event."""
    point = _bridge().CGEventGetLocation(event)

    return float(point.x), float(point.y)


def send_key(key: tuple[int, tuple[str, ...]] | str, down: bool, pid: int | None = None) -> None:
    """Post one physical or Unicode transition."""
    bridge = _bridge()
    code, modifiers = (0, ()) if isinstance(key, str) else key
    event = bridge.CGEventCreateKeyboardEvent(None, code, down)
    if isinstance(key, str):
        bridge.CGEventKeyboardSetUnicodeString(event, len(key.encode("utf-16-le")) // 2, key)

    flags = 0
    for modifier in modifiers:
        flags |= getattr(bridge, MODS[modifier])

    post(event, pid, flags)


def own_codes(codes: set[int], modifiers: set[int], mouse: bool = False) -> None:
    """Track only input this module pressed."""
    global _OWNED_MOUSE
    with _OWNED_LOCK:
        _OWNED_CODES.update(codes)
        _OWNED_MODIFIERS.update(modifiers)
        if mouse:
            _OWNED_MOUSE = True


def release_own(codes: set[int], modifiers: set[int], mouse: bool = False) -> None:
    """Forget input after its matching release."""
    global _OWNED_MOUSE
    with _OWNED_LOCK:
        _OWNED_CODES.difference_update(codes)
        _OWNED_MODIFIERS.difference_update(modifiers)
        if mouse:
            _OWNED_MOUSE = False


def owns_any() -> bool:
    """Check whether input is still held down."""
    with _OWNED_LOCK:
        return bool(_OWNED_CODES or _OWNED_MODIFIERS or _OWNED_MOUSE)


def pointer_position() -> tuple[float, float]:
    """Read the global pointer position."""
    bridge = _bridge()
    return event_location(bridge.CGEventCreate(None))


def pointer_idle_seconds() -> float:
    """Read seconds since the last physical pointer move."""
    bridge = _bridge()
    return float(bridge.CGEventSourceSecondsSinceLastEventType(
        bridge.kCGEventSourceStateHIDSystemState, bridge.kCGEventMouseMoved))


def _mouse_kind(bridge: Bridge, phase: MousePhase, button: str) -> tuple[int, int]:
    if phase == "move":
        return bridge.kCGEventMouseMoved, bridge.kCGMouseButtonLeft
    if phase == "drag":
        return bridge.kCGEventLeftMouseDragged, bridge.kCGMouseButtonLeft
    if button == "right":
        kind = bridge.kCGEventRightMouseDown if phase == "down" else bridge.kCGEventRightMouseUp
        return kind, bridge.kCGMouseButtonRight
    kind = bridge.kCGEventLeftMouseDown if phase == "down" else bridge.kCGEventLeftMouseUp
    return kind, bridge.kCGMouseButtonLeft


def send_mouse(request: MouseEvent, pid: int | None = None) -> None:
    """Post one mouse event through the selected bridge, to the session or to one process."""
    bridge = _bridge()
    kind, which = _mouse_kind(bridge, request.phase, request.button)
    event = bridge.CGEventCreateMouseEvent(None, kind, (request.x, request.y), which)
    bridge.CGEventSetFlags(event, 0)     # a new event takes the modifiers of the last combo: a click would only add
    if request.click_count is not None:
        bridge.CGEventSetIntegerValueField(event, bridge.kCGMouseEventClickState, request.click_count)

    post(event, pid)


def _release_mouse() -> None:
    x, y = pointer_position()
    send_mouse(MouseEvent("up", x, y))


def release_owned() -> int:
    """Release only inputs held by Airflow during a takeover."""
    global _OWNED_MOUSE
    with _OWNED_LOCK:
        codes = sorted(_OWNED_CODES | _OWNED_MODIFIERS)
        mouse = _OWNED_MOUSE
        _OWNED_CODES.clear()
        _OWNED_MODIFIERS.clear()
        _OWNED_MOUSE = False

    for code in codes:
        send_key((code, ()), False)
    if mouse:
        _release_mouse()

    return len(codes) + int(mouse)


def release_modifiers() -> None:
    """Explicitly release every modifier and the left mouse button."""
    global _OWNED_MOUSE
    for code in MODIFIER_KEYCODES:
        send_key((code, ()), False)

    _release_mouse()
    with _OWNED_LOCK:
        _OWNED_MOUSE = False
        _OWNED_CODES.clear()
        _OWNED_MODIFIERS.clear()


def media(name: str) -> None:
    """Post a system-wide media key pair."""
    from AppKit import NSEvent, NSEventTypeSystemDefined
    code = MEDIA[name]
    create = NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_
    for state in (0xA, 0xB):
        event = create(NSEventTypeSystemDefined, (0, 0), state << 8, 0, 0, None, 8, (code << 16) | (state << 8), -1)
        post(event.CGEvent(), flags=None)
        pause(0.01)
