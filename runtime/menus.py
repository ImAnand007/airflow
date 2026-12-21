from __future__ import annotations

import time
from collections.abc import Callable

from .axtree import note_context_menu, open_menu

MENU_ANCESTORS = 6      # how far up from an element the menu's holder is looked for


def note_open_menu(reader: object, handles: list[object], pid: int | None, wait_s: float,
                   poll_s: float, should_stop: Callable[[], bool],
                   point: tuple[float, float] | None = None) -> object | None:
    """Find the menu the app is showing and note it, so the next read lists its items.

    The menu a secondary click shows hangs from wherever the app puts it, so the element, its
    holders, the keyboard's element and its holders, the target window, the app and a hit test at
    the click point are all tried.

    Args:
        reader: The host reader whose accessibility tree is read.
        handles: The element the menu was asked of, then what holds it, nearest first.
        pid: The front app's process id.
        wait_s: How long to wait for the menu to appear.
        poll_s: How long between reads while waiting.
        should_stop: Whether the user cancelled.
        point: Where the click was made, for a hit test, or None.

    Returns:
        The element the open menu hangs from, or None when none can be read.
    """
    deadline = time.monotonic() + wait_s
    while True:
        if (handle := _note_the_open_menu(reader, handles, pid, point)) is not None:
            return handle
        if time.monotonic() >= deadline or should_stop():
            return None
        time.sleep(poll_s)


def _note_the_open_menu(reader: object, handles: list[object], pid: int | None,
                        point: tuple[float, float] | None) -> object | None:
    """Note the menu a candidate shows; the app may move it while it opens, so look again each time."""
    for handle in _hit_candidates(reader, pid, point) + _menu_candidates(reader, handles, pid):
        if _holds_open_menu(reader, handle):
            note_context_menu(handle, _asked(handles))
            return handle

    return None


def _asked(handles: list[object]) -> object | None:
    """The element the menu was asked of: the head of the chain the executor walked."""
    return handles[0] if handles else None


def _menu_candidates(reader: object, handles: list[object], pid: int | None) -> list[object]:
    """Where the app may hang the menu it just showed: the element and its holders, the keyboard's
    element and its holders, the target window and the app."""
    candidates = [handle for handle in handles if handle is not None]
    if not pid:
        return candidates

    app = reader.ax.app_element(int(pid))
    focused = reader.ax.attr_raw(app, "AXFocusedUIElement")
    candidates += [focused, app, _window(reader, app)]
    candidates += _holders(reader, focused)

    return _present(candidates)


def _window(reader: object, app: object) -> object | None:
    window = reader.ax.attr_raw(app, "AXFocusedWindow")
    if window is not None:
        return window
    windows = reader.ax.attr_raw(app, "AXWindows") or ()
    return next(iter(windows), None)


def _hit_candidates(reader: object, pid: int | None, point: tuple[float, float] | None) -> list[object]:
    """What accessibility finds at the click point and what holds it, nearest first."""
    if point is None or not pid:
        return []
    from . import pointwords
    try:
        hit = pointwords.element_at(reader, int(pid), point[0], point[1])
    except Exception:  # noqa: BLE001  a hit test that fails finds nothing
        return []
    return _present(_holders(reader, hit))


def _holders(reader: object, handle: object) -> list[object]:
    """The element and the elements it is inside, nearest first, up to MENU_ANCESTORS."""
    out, current = [], handle
    while current is not None and len(out) <= MENU_ANCESTORS:
        out.append(current)
        try:
            current = reader.ax.attr_raw(current, "AXParent")
        except Exception:  # noqa: BLE001  an element gone with its app ends the walk
            break
    return out


def _present(handles: list[object]) -> list[object]:
    return [handle for handle in handles if handle is not None]


def _holds_open_menu(reader: object, handle: object) -> bool:
    try:
        menu = open_menu(reader.ax, handle)
        return menu is not None and _lists_items(reader.ax, menu)
    except Exception:  # noqa: BLE001  the element went with its app
        return False


def _lists_items(ax: object, menu: object) -> bool:
    """Whether the menu lists an item that can be read and chosen; a menu still filling is not open yet."""
    for item in ax.attr_raw(menu, "AXChildren") or ():
        raw = ax.attrs(item, ("AXRole", "AXTitle")) or {}
        if raw.get("AXRole") == "AXMenuItem" and str(raw.get("AXTitle") or "").strip():
            return True

    return False
