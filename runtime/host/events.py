from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Protocol


MAGIC = 0x63686501
MODIFIER_KEYCODES = (55, 56, 58, 59)
MEDIA = {"playpause": 16, "next": 17, "previous": 18, "volumeup": 0, "volumedown": 1, "mute": 7}
MODS = {"cmd": "kCGEventFlagMaskCommand", "command": "kCGEventFlagMaskCommand",
        "shift": "kCGEventFlagMaskShift", "alt": "kCGEventFlagMaskAlternate",
        "option": "kCGEventFlagMaskAlternate", "opt": "kCGEventFlagMaskAlternate",
        "ctrl": "kCGEventFlagMaskControl", "control": "kCGEventFlagMaskControl"}

_OWNED_LOCK = threading.Lock()
_OWNED_CODES: set[int] = set()
_OWNED_MODIFIERS: set[int] = set()
_OWNED_MOUSE = False
_ACTING_ON: str | None = None
_QUARTZ = (
    "kCGMouseButtonLeft CGEventCreateMouseEvent kCGEventLeftMouseUp CGEventSetFlags CGEventMaskBit "
    "CGEventGetIntegerValueField CGEventCreateKeyboardEvent kCGEventKeyDown CGEventSetIntegerValueField "
    "kCGSessionEventTap kCGKeyboardEventKeycode kCGHeadInsertEventTap kCGEventTapOptionListenOnly "
    "kCGEventSourceUserData kCFRunLoopCommonModes CGEventTapEnable CGEventTapCreate CFRunLoopRun "
    "CFRunLoopGetCurrent CFRunLoopAddSource CFMachPortCreateRunLoopSource kCGMouseEventClickState "
    "kCGHIDEventTap kCGEventLeftMouseDown kCGEventKeyUp kCGEventFlagsChanged CGEventPost CGEventGetLocation "
    "CGEventPostToPid kCGScrollEventUnitPixel kCGKeyboardEventAutorepeat kCGEventMouseMoved kCGEventLeftMouseDragged "
    "CGMainDisplayID CGEventKeyboardSetUnicodeString CGEventGetFlags CGEventCreateScrollWheelEvent CGEventCreate "
    "CGDisplayBounds CFRunLoopStop").split()
_warm = False
_warm_lock = threading.Lock()


class Keyboard(Protocol):
    kCGEventSourceUserData: int

    def CGEventCreateKeyboardEvent(self, source: None, code: int, down: bool) -> object: ...
    def CGEventKeyboardSetUnicodeString(self, event: object, length: int, text: str) -> None: ...
    def CGEventSetFlags(self, event: object, flags: int) -> None: ...
    def CGEventSetIntegerValueField(self, event: object, field: int, tag: int) -> None: ...
    def CGEventGetIntegerValueField(self, event: object, field: int) -> int: ...
    def CGEventPost(self, tap: int, event: object) -> None: ...
    def CGEventPostToPid(self, pid: int, event: object) -> None: ...


_keyboard: Keyboard | None = None
_pause: Callable[[float], None] | None = None


def use_keyboard(keyboard: Keyboard | None, pause: Callable[[float], None] | None = None) -> None:
    """Select the keyboard bridge and clock, or restore system defaults."""
    global _keyboard, _pause
    _keyboard, _pause = keyboard, pause


def pause(seconds: float) -> None:
    """Pace keyboard events with the selected clock."""
    (_pause or time.sleep)(seconds)


def _bridge() -> Keyboard:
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


def acting_on(bundle_id: str | None) -> None:
    """Select the target application's input mode."""
    global _ACTING_ON
    _ACTING_ON = bundle_id or None


def is_hardware_app() -> bool:
    """Check whether the app requires hardware-level delivery."""
    from ..fast import config

    return _ACTING_ON is not None and _ACTING_ON in ((config().get("input") or {}).get("hardware_apps") or [])


def tap(bridge: object) -> int:
    """Use session delivery unless hardware input is required."""
    from ..fast import config

    where = "hid" if is_hardware_app() else str((config().get("input") or {}).get("tap", "session"))

    return getattr(bridge, "kCGHIDEventTap", 0) if where == "hid" else getattr(bridge, "kCGSessionEventTap", 1)


def post(event: object, pid: int | None = None) -> None:
    """Tag every event before routing it to a process or the system tap."""
    bridge = _bridge()
    bridge.CGEventSetIntegerValueField(event, bridge.kCGEventSourceUserData, MAGIC)
    if pid is not None:
        bridge.CGEventPostToPid(int(pid), event)
        return

    bridge.CGEventPost(tap(bridge), event)


def is_ours(event: object) -> bool:
    """Recognize events tagged by Freefall."""
    bridge = _bridge()

    return int(bridge.CGEventGetIntegerValueField(event, bridge.kCGEventSourceUserData)) == MAGIC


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

    bridge.CGEventSetFlags(event, flags)
    post(event, pid)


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
    import Quartz

    point = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))

    return float(point.x), float(point.y)


def _release_mouse() -> None:
    import Quartz

    position = pointer_position()
    post(Quartz.CGEventCreateMouseEvent(None, Quartz.kCGEventLeftMouseUp, position, Quartz.kCGMouseButtonLeft))


def release_owned() -> int:
    """Release only inputs held by Freefall during a takeover."""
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
    for code in MODIFIER_KEYCODES:
        send_key((code, ()), False)

    _release_mouse()
    with _OWNED_LOCK:
        _OWNED_CODES.clear()
        _OWNED_MODIFIERS.clear()


def media(name: str) -> None:
    """Post a system-wide media key pair."""
    from AppKit import NSEvent, NSEventTypeSystemDefined

    code = MEDIA[name]
    create = NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_
    for state in (0xA, 0xB):
        event = create(
            NSEventTypeSystemDefined, (0, 0), state << 8, 0, 0, None, 8, (code << 16) | (state << 8), -1)
        post(event.CGEvent())
        pause(0.01)
