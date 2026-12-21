from __future__ import annotations

from .. import handback, targetwindow
from ..host import windowid
from ..liveapps import app_exited, backend_of, window_is_live
from ..target import Target
from .enums import FocusRefusal

MODAL_ROLES = frozenset({"AXSheet", "AXDialog", "AXSystemDialog"})
MODAL_SUBROLES = frozenset({"AXDialog", "AXSystemDialog"})


def window_refusal(reader: object, target: Target) -> FocusRefusal | None:
    """Why the target's exact bound window cannot be proven now, or None when it can."""
    if target.window is None or target.window_number is None:
        return FocusRefusal.NO_WINDOW_PROOF
    if app_exited(reader, int(target.pid)) or not window_is_live(reader, target.window):
        return FocusRefusal.TARGET_CLOSED

    is_readable, focused = _read_focused_window(reader, int(target.pid))
    if not is_readable:
        return FocusRefusal.WINDOW_CHANGED
    if focused is not None and _is_modal(reader, focused):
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


def _read_focused_window(reader: object, pid: int) -> tuple[bool, object | None]:
    try:
        ax = backend_of(reader)
        return True, ax.attr_raw(ax.app_element(pid), "AXFocusedWindow")
    except Exception:  # noqa: BLE001  an app that cannot be read proves no exact window
        return False, None


def _is_modal(reader: object, focused: object) -> bool:
    try:
        ax = backend_of(reader)
        role = ax.attr(focused, "AXRole")
        subrole = ax.attr(focused, "AXSubrole")
    except Exception:  # noqa: BLE001  an unreadable focused window is treated as modal
        return True
    return role in MODAL_ROLES or subrole in MODAL_SUBROLES


def _focused_matches(reader: object, target: Target, focused: object | None) -> bool:
    if focused is None:
        return True
    number = _window_number(reader, focused)
    if number is not None:
        return number == target.window_number
    return focused == target.window


def _window_number(reader: object, window: object) -> int | None:
    ax = backend_of(reader)
    exact = windowid.window_id(ax, window)
    if exact is not None:
        return exact
    try:
        return int(ax.attr(window, "AXWindowNumber"))
    except (AttributeError, TypeError, ValueError):
        return None
