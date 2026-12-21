from __future__ import annotations

from typing import Protocol

from .liveapps import app_exited, backend_of, number_by_place, window_is_live


class WindowReader(Protocol):
    """A reader whose accessibility backend answers about the app's windows."""

    ax: object


def window_of(reader: WindowReader, pid: int) -> tuple[object | None, int | None]:
    """The window the app works in, asked of it: the one it names now, else its first, and the
    number it is given."""
    window = _ask_named_window(reader, pid)
    if window is None:
        window = _ask_first_window(reader, pid)
    if window is None:
        return None, None

    return window, window_number(reader, window)


def _ask_named_window(reader: WindowReader, pid: int) -> object | None:
    """The window the app itself names now: its focused one, a sheet's parent when a sheet is
    focused, else its main one."""
    ax = backend_of(reader)
    try:
        app = ax.app_element(pid)
        window = window_to_read(reader, app, ax.attr_raw(app, "AXFocusedWindow"))
        if window is None:
            window = ax.attr_raw(app, "AXMainWindow")
    except Exception:  # noqa: BLE001  an app that cannot be asked names no window
        return None
    return window


def _ask_first_window(reader: WindowReader, pid: int) -> object | None:
    """The first window the app lists, for an app that names no focused and no main one."""
    ax = backend_of(reader)
    try:
        return next(iter(ax.attr_raw(ax.app_element(pid), "AXWindows") or ()), None)
    except Exception:  # noqa: BLE001  an app that cannot be asked names no window
        return None


def window_to_read(reader: WindowReader, app: object, focused: object) -> object | None:
    """The window to read for an app: the focused one, unless it is a sheet (its parent window is
    read, with the sheet as the dialog) or a browser's transient bubble (the browser's main window)."""
    if focused is None:
        return None
    ax = backend_of(reader)
    try:
        raw = ax.attrs(focused, ("AXRole", "AXSubrole")) or {}
        if raw.get("AXRole") == "AXSheet":
            return ax.attr_raw(focused, "AXParent") or focused
        if raw.get("AXSubrole") != "AXUnknown" or not _app_is_browser(reader, ax.pid_of(app)):
            return focused
        main = ax.attr_raw(app, "AXMainWindow")
        if main is not None and ax.attr(main, "AXSubrole") == "AXStandardWindow":
            return main
    except Exception:  # noqa: BLE001  an app that cannot be asked reads as usual
        return focused
    return focused


def resolve_keyboard_window(reader: WindowReader, focused: object) -> object | None:
    """The window a key reaches: the focused one, or a sheet's parent window, the one a read shows
    for it. A browser's transient bubble is not folded into its main window here, because a key the
    app sends to the bubble would land in a window a read never showed."""
    if focused is None:
        return None
    ax = backend_of(reader)
    try:
        if ax.attr(focused, "AXRole") == "AXSheet":
            return ax.attr_raw(focused, "AXParent") or focused
    except Exception:  # noqa: BLE001  an app that cannot be asked reads as usual
        return focused
    return focused


def _app_is_browser(reader: WindowReader, pid: int) -> bool:
    """Whether an app is a browser: asked of the reader when it can say, else of its own records."""
    ask = getattr(reader, "is_browser_app", None)
    if callable(ask):
        return bool(ask(pid))
    from .fast import config
    record = getattr(reader, "app_by_pid", None)
    bundle = (record(pid) or {}).get("bundle_id") if callable(record) else None
    return bool(bundle) and bundle in (config().get("browser_bundles") or [])


def window_number(reader: WindowReader, window: object) -> int | None:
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


def ask_window(reader: WindowReader, pid: int) -> object | None:
    """The window the app names now, asked of it: the one a verification reads, so a window the app
    has left ends what the command may still do there."""
    from . import target

    window, number = window_of(reader, pid)
    target.keep_window(pid, window, number)

    return window


def refresh_window(reader: WindowReader, pid: int) -> object | None:
    """The window the app reports as focused now, for a read: the one it names now, else the window
    remembered at binding time, else the first it lists, so a read follows the app's own window and
    never a stale one."""
    from . import target

    window = _ask_named_window(reader, pid)
    if window is not None:
        target.keep_window(pid, window, window_number(reader, window))
        return window

    window = pinned_window(reader, pid)
    if window is not None:
        return window

    window = _ask_first_window(reader, pid)
    if window is not None:
        target.keep_window(pid, window, window_number(reader, window))

    return window


def pinned_window(reader: WindowReader, pid: int) -> object | None:
    """The window a delivery still belongs to: the one a command was verified on while that
    answers, and nothing when it stopped, so a delivery never lands in another window."""
    from . import target

    pinned = target.current()
    if pinned is None or pinned.pid != int(pid) or pinned.window is None:
        return None
    return pinned.window if window_is_live(reader, pinned.window) else None


def window_now(reader: WindowReader, pid: int) -> tuple[object | None, int | None]:
    """The app's window as this read has it and the number the window manager gives it."""
    from . import target

    window = refresh_window(reader, pid)
    if window is None:
        return None, None

    pinned = target.current()
    if pinned is not None and pinned.pid == int(pid) and pinned.window_number is not None:
        return window, pinned.window_number

    return window, window_number(reader, window)


def key_window_changed(reader: WindowReader, snapshot: object) -> bool:
    """Whether a key sent to the app in front would land in another window than the one a command
    read: its app is in front, and the window it focuses now is not the window the read was on."""
    from . import target

    pinned = target.current()
    if pinned is None or not pinned.in_front(reader):
        return False
    binding = getattr(snapshot, "binding", None)
    window = getattr(binding, "window", None) if binding is not None else None
    verified = pinned.window if window is None else window
    if verified is None:
        return False
    focused = _focused_window(reader, pinned.pid)
    return focused is not None and focused != verified


def _focused_window(reader: WindowReader, pid: int) -> object | None:
    """The window an app itself says has the keyboard: a sheet resolves to its parent window, the
    one a read shows; a browser's transient bubble is taken as it is, since a key would land there."""
    try:
        ax = backend_of(reader)
        app = ax.app_element(pid)
        return resolve_keyboard_window(reader, ax.attr_raw(app, "AXFocusedWindow"))
    except Exception:  # noqa: BLE001  an app that cannot be asked names no window
        return None


def window_gone_stop(reader: WindowReader, is_app_key: bool) -> str | None:
    """Why the command cannot act on its target, or None while the action may still run.

    A key with no element is addressed to the target app, so it is still sent while that app is
    alive and in front (that is how a new window is made); a line that names an element of the
    closed window is refused.
    """
    from . import successor, target

    pinned = target.current()
    if pinned is not None and pinned.is_alive(reader):
        return None
    if pinned is None and not target.window_closed():
        return None
    gone = pinned if pinned is not None else target.closed_app()
    if is_app_key and _reaches_its_app(reader, gone):
        return None
    if pinned is not None:
        if successor.is_shown(reader, pinned):
            return None
        target.mark_closed()
    return target.WINDOW_CLOSED


def _reaches_its_app(reader: WindowReader, app: object | None) -> bool:
    """Whether a key with no element is still sent to the app: it is alive and in front."""
    if app is None or app_exited(reader, app.pid):
        return False
    return app.in_front(reader)
