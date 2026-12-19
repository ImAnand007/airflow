from __future__ import annotations

import time
from collections.abc import Callable

from . import layout
from .host import events
from .host.events import (
    MAGIC as MAGIC, MEDIA, MODIFIER_KEYCODES as MODIFIER_KEYCODES, MODS, acting_on as acting_on,
    is_hardware_app, is_ours as is_ours, media, own_codes as _own_codes, owns_any as owns_any,
    pointer_position, post as _post, release_modifiers as release_modifiers, release_own as _release_own,
    release_owned as release_owned, tap as _tap, warm as warm,
)
from .layout import KEYCODES, Stroke

_MODIFIER_CODES = {"cmd": 55, "command": 55, "shift": 56, "alt": 58, "option": 58, "opt": 58,
                   "ctrl": 59, "control": 59}
DRAG_HOLD_START_S = 0.15
DRAG_HOLD_END_S = 0.3
_PRESS_HOLD_SECONDS = 0.01
_PHONE_HOLD_SECONDS = 0.008
_PHONE_STEP_SECONDS = 0.012


class KeyError_(ValueError):
    pass


def parse_combo_parts(combo: str) -> tuple[str, list[str]]:
    """Split a combo into its key and its modifiers."""
    parts = [part for part in combo.lower().replace(" ", "").split("+") if part]
    if not parts:
        raise KeyError_("empty key combo")

    *modifiers, key = parts
    if any(modifier not in MODS for modifier in modifiers):
        raise KeyError_(f"unknown key in {combo!r}")

    return key, modifiers


def parse_combo(combo: str) -> tuple[int, list[str]]:
    """Return a combo's US key code and modifiers."""
    key, modifiers = parse_combo_parts(combo)
    if key not in KEYCODES:
        raise KeyError_(f"unknown key in {combo!r}")

    return KEYCODES[key], modifiers


def _resolve_combo(combo: str, hardware: bool) -> Stroke:
    key, modifiers = parse_combo_parts(combo)
    if hardware or len(key) > 1:
        if key not in KEYCODES:
            raise KeyError_(f"unknown key in {combo!r}")

        return Stroke(KEYCODES[key], tuple(modifiers))

    stroke = layout.resolve(key)
    if stroke is None:
        raise KeyError_(f"unknown key {key!r}")

    held = tuple(modifiers) + tuple(modifier for modifier in stroke.modifiers if modifier not in modifiers)

    return Stroke(stroke.keycode, held)


def press(combo: str, should_stop: Callable[[], bool] | None = None, pid: int | None = None) -> bool:
    """Press and release a key combo, allowing cancellation before the effect."""
    if should_stop is not None and should_stop():
        return False

    name = combo.lower().replace(" ", "")
    if name in MEDIA:
        media(name)
        return True

    hardware = is_hardware_app()
    stroke = _resolve_combo(combo, hardware)
    if hardware and stroke.modifiers:
        _stroke(stroke)
        return True

    # Phone mirroring drops process-targeted events, even for unmodified keys.
    target = None if hardware else pid
    modifiers = {_MODIFIER_CODES[modifier] for modifier in stroke.modifiers}
    _own_codes({stroke.keycode}, modifiers)

    try:
        events.send_key(stroke, True, target)
        events.pause(_PRESS_HOLD_SECONDS)

        return should_stop is None or not should_stop()
    finally:
        events.send_key(stroke, False, target)
        _release_own({stroke.keycode}, modifiers)


def type_text(text: str, chunk: int = 16, delay: float = 0.004,
              should_stop: Callable[[], bool] | None = None, pid: int | None = None) -> bool:
    """Use physical keys for single characters and Unicode for text fields or unmapped keys."""
    if is_hardware_app():
        return _type_as_keys(text, should_stop)

    for start in range(0, len(text), chunk):
        if should_stop is not None and should_stop():
            return False

        part = text[start:start + chunk]
        stroke = layout.resolve(part) if chunk == 1 else None
        for down in (True, False):
            events.send_key(stroke or part, down, pid)

        events.pause(delay)

    return True


def _stroke(stroke: Stroke) -> None:
    codes = [_MODIFIER_CODES[modifier] for modifier in stroke.modifiers]
    _own_codes({stroke.keycode}, set(codes))

    try:
        for code in codes:
            events.send_key(Stroke(code, ()), True)

        events.send_key(Stroke(stroke.keycode, ()), True)
        events.pause(_PHONE_HOLD_SECONDS)
        events.send_key(Stroke(stroke.keycode, ()), False)
    finally:
        for code in reversed(codes):
            events.send_key(Stroke(code, ()), False)

        _release_own({stroke.keycode}, set(codes))


def _type_as_keys(text: str, should_stop: Callable[[], bool] | None = None) -> bool:
    for character in text:
        if should_stop is not None and should_stop():
            return False

        for stroke in layout.phone_strokes(character):
            _stroke(stroke)

        events.pause(_PHONE_STEP_SECONDS)

    return True


def click(x: float, y: float, count: int = 1,
          should_stop: Callable[[], bool] | None = None, button: str = "left", settle_s: float = 0.04) -> bool:
    """Click at a point; count=2 is a double click."""
    import Quartz as Q
    down, up, which = ((Q.kCGEventRightMouseDown, Q.kCGEventRightMouseUp, Q.kCGMouseButtonRight) if button == "right"
                       else (Q.kCGEventLeftMouseDown, Q.kCGEventLeftMouseUp, Q.kCGMouseButtonLeft))
    for n in range(1, count + 1):
        if should_stop is not None and should_stop():
            return False
        _own_codes(set(), set(), mouse=True)
        stopped = False
        try:
            ev = Q.CGEventCreateMouseEvent(None, down, (x, y), which)
            if count > 1:
                Q.CGEventSetIntegerValueField(ev, Q.kCGMouseEventClickState, n)
            _post(ev)
            time.sleep(0.02)
            stopped = bool(should_stop is not None and should_stop())
        finally:
            ev = Q.CGEventCreateMouseEvent(None, up, (x, y), which)
            if count > 1:
                Q.CGEventSetIntegerValueField(ev, Q.kCGMouseEventClickState, n)
            _post(ev)
            _release_own(set(), set(), mouse=True)
        if stopped:
            return False
        if settle_s > 0 or n < count:
            time.sleep(settle_s if settle_s > 0 else 0.04)
    return True


def decimal_separator() -> str:
    """Read the local decimal separator."""
    try:
        import Foundation
    except ImportError:
        return "."

    mark = Foundation.NSLocale.currentLocale().decimalSeparator()

    return str(mark) if mark else "."


def date_order() -> str:
    """Read the local numeric date pattern."""
    try:
        import Foundation
    except ImportError:
        return ""

    locale = Foundation.NSLocale.currentLocale()
    pattern = Foundation.NSDateFormatter.dateFormatFromTemplate_options_locale_("ddMMyyyy", 0, locale)

    return str(pattern) if pattern else ""


def pointer_idle_seconds() -> float:
    """Read seconds since the last physical pointer move."""
    import Quartz as Q
    return float(Q.CGEventSourceSecondsSinceLastEventType(Q.kCGEventSourceStateHIDSystemState, Q.kCGEventMouseMoved))


def move_pointer(x: float, y: float) -> None:
    """Put the pointer at (x, y) at once, with nothing held down."""
    import Quartz as Q
    _post(Q.CGEventCreateMouseEvent(None, Q.kCGEventMouseMoved, (x, y), Q.kCGMouseButtonLeft))


def glide_to(x: float, y: float, ms: int = 180, steps: int = 14,
             should_stop: Callable[[], bool] | None = None) -> bool:
    """Move the pointer along an eased path, checking for cancellation at each step."""
    import Quartz as Q
    x0, y0 = pointer_position()
    if abs(x - x0) + abs(y - y0) < 3:
        return True
    for i in range(1, steps + 1):
        if should_stop is not None and should_stop():
            return False
        t = i / steps
        e = t * t * (3 - 2 * t)
        point = (x0 + (x - x0) * e, y0 + (y - y0) * e)
        ev = Q.CGEventCreateMouseEvent(None, Q.kCGEventMouseMoved, point, Q.kCGMouseButtonLeft)
        _post(ev)
        time.sleep(ms / 1000 / steps)
    return True


def drag(x1: float, y1: float, x2: float, y2: float, ms: int = 350, steps: int = 24,
         should_stop: Callable[[], bool] | None = None) -> bool:
    """Drag between two points, releasing the mouse if interrupted."""
    import Quartz as Q
    if should_stop is not None and should_stop():
        return False
    _own_codes(set(), set(), mouse=True)
    _post(Q.CGEventCreateMouseEvent(None, Q.kCGEventLeftMouseDown, (x1, y1), Q.kCGMouseButtonLeft))
    time.sleep(DRAG_HOLD_START_S)
    cx, cy = x1, y1
    for i in range(1, steps + 1):
        if should_stop is not None and should_stop():
            _post(Q.CGEventCreateMouseEvent(None, Q.kCGEventLeftMouseUp, (cx, cy), Q.kCGMouseButtonLeft))
            _release_own(set(), set(), mouse=True)
            return False
        t = i / steps
        e = t * t * (3 - 2 * t)
        cx, cy = x1 + (x2 - x1) * e, y1 + (y2 - y1) * e
        _post(Q.CGEventCreateMouseEvent(None, Q.kCGEventLeftMouseDragged, (cx, cy), Q.kCGMouseButtonLeft))
        time.sleep(ms / 1000 / steps)
    time.sleep(DRAG_HOLD_END_S)
    _post(Q.CGEventCreateMouseEvent(None, Q.kCGEventLeftMouseUp, (x2, y2), Q.kCGMouseButtonLeft))
    _release_own(set(), set(), mouse=True)
    return True
