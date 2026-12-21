from __future__ import annotations

import time
from collections.abc import Callable

from .axtree import note_context_menu, open_menu


def note_open_menu(reader: object, handles: list[object], pid: int | None,
                   wait_s: float, poll_s: float, should_stop: Callable[[], bool]) -> object | None:
    """Find the menu the app is showing and note it, so the next read lists its items.

    The menu a secondary click shows is not always a child of the element it was asked of, so the
    app's focused element and the app itself are tried as well.

    Args:
        reader: The host reader whose accessibility tree is read.
        handles: The element the menu was asked of, then what holds it, nearest first.
        pid: The front app's process id.
        wait_s: How long to wait for the menu to appear.
        poll_s: How long between reads while waiting.
        should_stop: Whether the user cancelled.

    Returns:
        The element the open menu hangs from, or None when none can be read.
    """
    candidates = _menu_candidates(reader, handles, pid)
    deadline = time.monotonic() + wait_s
    while True:
        for handle in candidates:
            if _holds_open_menu(reader, handle):
                note_context_menu(handle)
                return handle
        if time.monotonic() >= deadline or should_stop():
            return None
        time.sleep(poll_s)


def _menu_candidates(reader: object, handles: list[object], pid: int | None) -> list[object]:
    """Where the app may hang the menu it just showed: the element, the keyboard's element, the app."""
    candidates = [handle for handle in handles if handle is not None]
    if not pid:
        return candidates

    app = reader.ax.app_element(int(pid))
    candidates += [reader.ax.attr_raw(app, "AXFocusedUIElement"), app]

    return [handle for handle in candidates if handle is not None]


def _holds_open_menu(reader: object, handle: object) -> bool:
    try:
        return open_menu(reader.ax, handle) is not None
    except Exception:  # noqa: BLE001  the element went with its app
        return False
