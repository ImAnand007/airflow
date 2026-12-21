from __future__ import annotations

from .. import handback, targetwindow
from ..host import focus as host_focus
from ..liveapps import app_exited, window_is_live
from ..target import Target
from .enums import FocusRefusal


def window_refusal(reader: object, target: Target) -> FocusRefusal | None:
    """Why the target's exact bound window cannot be proven now, or None when it can."""
    if target.window is None or target.window_number is None:
        return FocusRefusal.NO_WINDOW_PROOF
    if app_exited(reader, int(target.pid)) or not window_is_live(reader, target.window):
        return FocusRefusal.TARGET_CLOSED

    focused = host_focus.focused_window(reader, int(target.pid))
    if focused is None:
        return FocusRefusal.WINDOW_CHANGED
    if host_focus.is_modal(reader, focused):
        return FocusRefusal.MODAL_CHANGE
    if not _focused_matches(reader, target, focused):
        return FocusRefusal.WINDOW_CHANGED

    window, number = targetwindow.window_of(reader, int(target.pid))
    if window is None:
        return FocusRefusal.TARGET_CLOSED
    if number != target.window_number or not window_is_live(reader, window):
        return FocusRefusal.WINDOW_CHANGED
    return None


def is_in_front(reader: object, pid: int) -> bool:
    """Whether the app at `pid` holds the front now."""
    return handback.target_in_front(reader, int(pid))


def _focused_matches(reader: object, target: Target, focused: object) -> bool:
    number = host_focus.window_number(reader, focused)
    if number is not None:
        return number == target.window_number
    return focused == target.window
