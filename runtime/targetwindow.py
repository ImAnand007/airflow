from __future__ import annotations

from .liveapps import backend_of, number_by_place, window_is_live


def window_of(reader, pid: int) -> tuple[object | None, int | None]:
    """The window the app works in, asked of it: its focused window, else its main one, which an
    app that is not active still names, else its first, and the number it is given."""
    ax = backend_of(reader)
    try:
        app = ax.app_element(pid)
        window = ax.attr_raw(app, "AXFocusedWindow")
        if window is None:
            window = ax.attr_raw(app, "AXMainWindow")
        if window is None:
            window = next(iter(ax.attr_raw(app, "AXWindows") or ()), None)
    except Exception:
        return None, None

    if window is None:
        return None, None

    return window, window_number(reader, window)


def window_number(reader, window) -> int | None:
    """The number the window manager uses for a window: the one the host resolves exactly, else the
    one the app reports, else the one of its process's window in that place."""
    from .host import windowid

    ax = backend_of(reader)
    exact = windowid.window_id(ax, window)
    if exact is not None:
        return exact

    try:
        return int(ax.attr(window, "AXWindowNumber"))
    except (AttributeError, TypeError, ValueError):
        return number_by_place(reader, window)


def ask_window(reader, pid: int) -> object | None:
    """The window the app names now, asked of it: the one a verification reads, so a window the app
    has left ends what the command may still do there."""
    from . import target

    window, number = window_of(reader, pid)
    target.keep_window(pid, window, number)

    return window


def refresh_window(reader, pid: int) -> object | None:
    """The app's window for a read: the one it was pinned to while that still answers, so a read
    never asks a busy app for it again; a window that stopped answering is looked up."""
    from . import target

    pinned = target.current()
    if pinned is not None and pinned.pid == int(pid) and pinned.window is not None:
        if window_is_live(reader, pinned.window):
            return pinned.window

    return ask_window(reader, pid)


def window_now(reader, pid: int) -> tuple[object | None, int | None]:
    """The app's window as this read has it and the number the window manager gives it."""
    from . import target

    window = refresh_window(reader, pid)
    if window is None:
        return None, None

    pinned = target.current()
    if pinned is not None and pinned.pid == int(pid) and pinned.window_number is not None:
        return window, pinned.window_number

    return window, window_number(reader, window)
