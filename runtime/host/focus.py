from __future__ import annotations

from typing import Protocol

from . import windowid

MODAL_ROLES = frozenset({"AXSheet", "AXDialog", "AXSystemDialog"})
MODAL_SUBROLES = frozenset({"AXDialog", "AXSystemDialog"})


class Accessibility(Protocol):
    def app_element(self, pid: int) -> object: ...

    def attr_raw(self, handle: object, name: str) -> object: ...

    def attr(self, handle: object, name: str) -> object: ...


def focused_window(reader: object, pid: int) -> object | None:
    """The window the app says has keyboard focus, or None when it cannot be read."""
    try:
        accessibility = _accessibility(reader)
        return accessibility.attr_raw(accessibility.app_element(int(pid)), "AXFocusedWindow")
    except Exception:  # noqa: BLE001  an app that cannot be read proves no exact window
        return None


def is_modal(reader: object, window: object) -> bool:
    """Whether a window is a sheet or dialog; an unreadable window is treated as modal."""
    try:
        accessibility = _accessibility(reader)
        role = accessibility.attr_raw(window, "AXRole")
        subrole = accessibility.attr_raw(window, "AXSubrole")
    except Exception:  # noqa: BLE001  an unreadable focused window is treated as modal
        return True
    if not isinstance(role, str) or not role:
        return True
    if not isinstance(subrole, str) or not subrole:
        return True
    return role in MODAL_ROLES or subrole in MODAL_SUBROLES


def window_number(reader: object, window: object) -> int | None:
    """The window manager's number for a window, or None when it cannot be told."""
    accessibility = _accessibility(reader)
    exact = windowid.window_id(accessibility, window)
    if exact is not None:
        return exact
    try:
        return int(accessibility.attr(window, "AXWindowNumber"))
    except (AttributeError, TypeError, ValueError):
        return None


def _accessibility(reader: object) -> Accessibility:
    accessibility = getattr(reader, "ax", None)
    return getattr(accessibility, "ax", accessibility)
