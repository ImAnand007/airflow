from __future__ import annotations

import re
import time
from collections.abc import Callable

from . import layout
from .host import events
from .host.events import (
    MAGIC as MAGIC, MEDIA, MODIFIER_KEYCODES as MODIFIER_KEYCODES, MODS, acting_on as acting_on,
    is_hardware_app, is_ours as is_ours, media, own_codes as _own_codes, owns_any as owns_any,
    pointer_position, release_modifiers as release_modifiers, release_own as _release_own,
    release_owned as release_owned, warm as warm,
)
from .layout import KEYCODES, MOVING_STROKES, Stroke

_post = events.post
_tap = events.tap

_MODIFIER_CODES = {"cmd": 55, "command": 55, "shift": 56, "alt": 58, "option": 58, "opt": 58,
                   "ctrl": 59, "control": 59}
DRAG_HOLD_START_S = 0.15
DRAG_HOLD_END_S = 0.3
_CELL_PAUSE_SECONDS = 0.05     # a sheet closes a cell and opens the next: keys that come sooner stay in the first
_PRESS_HOLD_SECONDS = 0.01
_PHONE_HOLD_SECONDS = 0.008
_PHONE_STEP_SECONDS = 0.012
_MOVING_CHARACTER = re.compile("([\n\t])")


class KeyError_(ValueError):
    pass


def parse_combo_parts(combo: str) -> tuple[str, list[str]]:
    """Split a combo into its key and its modifiers."""
    parts = [part for part in combo.lower().replace(" ", "").split("+") if part]
    if not parts:
        raise KeyError_("empty key combo")

    *modifiers, key = parts
    key = layout.CHARACTER_NAMES.get(key, key)
    if any(modifier not in MODS for modifier in modifiers):
        raise KeyError_(f"unknown key in {combo!r}")

    return key, modifiers


def parse_combo(combo: str) -> tuple[int, list[str]]:
    """Return a combo's US key code and modifiers."""
    key, modifiers = parse_combo_parts(combo)
    if key not in KEYCODES:
        raise KeyError_(f"unknown key in {combo!r}")

    return KEYCODES[key], modifiers


def resolve_combo(combo: str, hardware: bool,
                  resolve_character: Callable[[str], Stroke | None]) -> Stroke:
    """Resolve a combo into a physical stroke for the selected input mode."""
    key, modifiers = parse_combo_parts(combo)
    if hardware and key in layout.SHIFTED:
        return Stroke(KEYCODES[layout.SHIFTED[key]], (*modifiers, "shift"))
    if hardware or len(key) > 1:
        if key not in KEYCODES:
            raise KeyError_(f"unknown key in {combo!r}")

        return Stroke(KEYCODES[key], tuple(modifiers))

    stroke = resolve_character(key)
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
    stroke = resolve_combo(combo, hardware, layout.resolve)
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
              should_stop: Callable[[], bool] | None = None, pid: int | None = None, fills_cells: bool = False) -> bool:
    """Use physical keys for single characters, line breaks and tabs, and Unicode for text fields or unmapped keys.

    fills_cells: the text goes in a sheet, where a line break or a tab changes cell. A text with tabs always does.
    """
    if is_hardware_app():
        return _type_as_keys(text, should_stop)

    fills_cells = fills_cells or "\t" in text
    for part in _parts(text, chunk):
        if should_stop is not None and should_stop():
            return False

        moving = MOVING_STROKES.get(part)
        stroke = moving or (layout.resolve(part) if chunk == 1 else None)
        if moving and fills_cells:
            events.pause(_CELL_PAUSE_SECONDS)
        for down in (True, False):
            events.send_key(stroke or part, down, pid)

        events.pause(_CELL_PAUSE_SECONDS if moving and fills_cells else delay)

    return True


def _parts(text: str, chunk: int) -> list[str]:
    """What each key event carries: a line break or a tab alone, and the rest in pieces."""
    return [run[start:start + chunk] for run in _MOVING_CHARACTER.split(text) for start in range(0, len(run), chunk)]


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
    for n in range(1, count + 1):
        if should_stop is not None and should_stop():
            return False
        _own_codes(set(), set(), mouse=True)
        stopped = False
        click_count = n if count > 1 else None
        try:
            events.send_mouse(events.MouseEvent("down", x, y, button, click_count))
            time.sleep(0.02)
            stopped = bool(should_stop is not None and should_stop())
        finally:
            events.send_mouse(events.MouseEvent("up", x, y, button, click_count))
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
    return events.pointer_idle_seconds()


def move_pointer(x: float, y: float) -> None:
    """Put the pointer at (x, y) at once, with nothing held down."""
    events.send_mouse(events.MouseEvent("move", x, y))


def glide_to(x: float, y: float, ms: int = 180, steps: int = 14,
             should_stop: Callable[[], bool] | None = None) -> bool:
    """Move the pointer along an eased path, checking for cancellation at each step."""
    x0, y0 = pointer_position()
    if abs(x - x0) + abs(y - y0) < 3:
        return True
    for i in range(1, steps + 1):
        if should_stop is not None and should_stop():
            return False
        t = i / steps
        e = t * t * (3 - 2 * t)
        point = (x0 + (x - x0) * e, y0 + (y - y0) * e)
        events.send_mouse(events.MouseEvent("move", point[0], point[1]))
        time.sleep(ms / 1000 / steps)
    return True


def drag(x1: float, y1: float, x2: float, y2: float, ms: int = 350, steps: int = 24,
         should_stop: Callable[[], bool] | None = None) -> bool:
    """Drag between two points, releasing the mouse if interrupted."""
    if should_stop is not None and should_stop():
        return False
    _own_codes(set(), set(), mouse=True)
    events.send_mouse(events.MouseEvent("down", x1, y1))
    time.sleep(DRAG_HOLD_START_S)
    cx, cy = x1, y1
    for i in range(1, steps + 1):
        if should_stop is not None and should_stop():
            events.send_mouse(events.MouseEvent("up", cx, cy))
            _release_own(set(), set(), mouse=True)
            return False
        t = i / steps
        e = t * t * (3 - 2 * t)
        cx, cy = x1 + (x2 - x1) * e, y1 + (y2 - y1) * e
        events.send_mouse(events.MouseEvent("drag", cx, cy))
        time.sleep(ms / 1000 / steps)
    time.sleep(DRAG_HOLD_END_S)
    events.send_mouse(events.MouseEvent("up", x2, y2))
    _release_own(set(), set(), mouse=True)
    return True
