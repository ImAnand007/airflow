from __future__ import annotations

import threading
import time
from dataclasses import dataclass, replace

from . import pinning
from .liveapps import app_exited, backend_of, number_by_place, running_app, window_is_live
from .liveapps import frame_of as frame_of
from .liveapps import the_one_at as the_one_at

WINDOW_CLOSED = "its window was closed"
DEFAULT_WINDOW_GRACE_IN_SECONDS = 0.8
DEFAULT_APP_WAIT_IN_SECONDS = 3.0


@dataclass(frozen=True)
class Target:
    """The app one command is working in: its window is resolved again at each read."""

    pid: int
    bundle_id: str
    path: str
    name: str
    window: object | None = None
    window_number: int | None = None

    def application(self) -> dict:
        """The app as a read answers it while this target is pinned."""
        return {"name": self.name, "bundle_id": self.bundle_id, "pid": self.pid, "path": self.path,
                "regular": True, "via": "target"}

    def is_alive(self, reader) -> bool:
        """Whether the app is still the command's target: it answers, and it has a window or was
        opened without one and is still within the short wait for one to appear."""
        if app_exited(reader, self.pid):
            return False
        if self.window is not None and window_is_live(reader, self.window):
            return True
        window, _ = window_of(reader, self.pid)
        if window is not None and window_is_live(reader, window):
            return True
        return self.window is None and _within_grace()

    def in_front(self, reader) -> bool:
        """Whether its app is the one the system has in front now."""
        front = actual_front(reader)
        return bool(front) and int(front.get("pid") or 0) == self.pid

    def with_window(self, reader) -> Target:
        """This target with its app's current window, for a delivery to its process."""
        window, number = window_of(reader, self.pid)
        return replace(self, window=window, window_number=number)

    def bring_forward(self, reader, timeout: float = 1.0) -> bool:
        """Bring its app forward, raising its current window, and say whether it got there."""
        window = refresh_window(reader, self.pid)
        try:
            ax = reader.ax
            ax.set_attr(ax.app_element(self.pid), "AXFrontmost", True)
            if window is not None:
                ax.AS.AXUIElementPerformAction(window, "AXRaise")
                ax.set_attr(window, "AXMain", True)
                ax.set_attr(window, "AXFocused", True)
        except Exception:
            return False

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.in_front(reader):
                return True
            reader.pump(0.05)
        return self.in_front(reader)


_LOCK = threading.RLock()
_PINNED: Target | None = None
_READER: object | None = None
_CLOSED = False
_WINDOWLESS_SINCE: float | None = None


def current() -> Target | None:
    """The target of the command being carried out, or None."""
    with _LOCK:
        return _PINNED


def window_closed() -> bool:
    """Whether the command's target window was seen to disappear."""
    with _LOCK:
        return _CLOSED


def clear() -> None:
    """Forget the target: the command it belonged to is over."""
    global _PINNED, _READER, _CLOSED, _WINDOWLESS_SINCE
    with _LOCK:
        _PINNED, _READER, _CLOSED, _WINDOWLESS_SINCE = None, None, False, None


def is_enabled() -> bool:
    """Whether commands may work in a window that is not in front."""
    from . import preferences
    from .fast import config
    return preferences.background_enabled(bool((config().get("background") or {}).get("enabled", True)))


def brings_window_forward() -> bool:
    """Whether a pointer action brings its window to the front, or fails without it."""
    from .fast import config
    return bool((config().get("background") or {}).get("bring_forward", True))


def is_in_background() -> bool:
    """Whether a target is pinned and its app is known to be another one than the front app."""
    pinned = current()
    with _LOCK:
        reader = _READER
    if pinned is None or reader is None or not is_enabled():
        return False
    front = actual_front(reader)
    if not front or not front.get("pid"):
        return False                    # an unknown front app stops the command like any input
    return int(front["pid"]) != pinned.pid


def is_target_behind(reader) -> bool:
    """Whether a target is pinned and its app is not the one in front; unknown counts as behind."""
    pinned = current()
    if pinned is None or not is_enabled():
        return False
    return not pinned.in_front(reader)


def is_current(target: Target) -> bool:
    """Whether this target is still the command's target, whatever window it now has."""
    pinned = current()
    return pinned is not None and pinned.pid == target.pid


def actual_front(reader) -> dict | None:
    """The app the system has in front, pinned target or not."""
    ask = getattr(reader, "actual_front", None)
    if ask is None:
        return None
    try:
        return ask()
    except Exception:
        return None


def pinned_front(reader) -> dict | None:
    """The app a read answers: the pinned one while its app lives, else None."""
    pinned = current()
    if pinned is None:
        return None
    if not pinned.is_alive(reader):
        mark_closed()
        return None
    await_window(reader, pinned)
    return pinned.application()


def mark_closed() -> None:
    """Unpin a target whose window is gone, remembering why the command has to stop."""
    global _PINNED, _READER, _CLOSED
    with _LOCK:
        _PINNED, _READER = None, None
        _CLOSED = True


def await_window(reader, pinned: Target) -> object | None:
    """Wait a short named time, where a read needs it, for a target opened without a window to
    show one; None when it still has none."""
    window = refresh_window(reader, pinned.pid)
    if window is not None:
        return window

    deadline = pinning.now() + _grace_in_seconds()
    while pinning.now() < deadline:
        reader.pump(0.05)
        window = refresh_window(reader, pinned.pid)
        if window is not None:
            return window
    return None


def refresh_window(reader, pid: int) -> object | None:
    """The app's current window, kept on the target when it is the one: a window that closed while
    the app has another is simply followed."""
    window, number = window_of(reader, pid)
    global _PINNED, _WINDOWLESS_SINCE
    with _LOCK:
        pinned = _PINNED
        if pinned is None or pinned.pid != int(pid):
            return window
        if window is not None:
            _WINDOWLESS_SINCE = None
            if pinned.window is not window or pinned.window_number != number:
                _PINNED = replace(pinned, window=window, window_number=number)
    return window


def window_of(reader, pid: int) -> tuple[object | None, int | None]:
    """The app's focused window (else its main one, else its first) and the number it is given."""
    ax = backend_of(reader)
    try:
        app = ax.app_element(pid)
        window = ax.attr_raw(app, "AXFocusedWindow") or ax.attr_raw(app, "AXMainWindow")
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


def move(reader, path: str) -> Target | None:
    """Make the running app at `path` the target; a move that finds no app keeps the previous one."""
    record = running_app(reader, path)
    if not record or not record.get("pid"):
        return None
    return _bind(reader, record)


def pin(reader, app_path: str | None = None, timeout: float | None = None) -> Target | None:
    """Make the app the command is about the target, waiting for an opened app to appear."""
    if not is_enabled():
        clear()
        return None
    return pin_window(reader, app_path, timeout)


def pin_window(reader, app_path: str | None = None, timeout: float | None = None) -> Target | None:
    """Bind an enabled command to an app: the one at `app_path`, else the one in front."""
    clear()
    record = _wait_for_app(reader, app_path, timeout) if app_path else actual_front(reader)
    if not record or not record.get("pid"):
        return None
    return _bind(reader, record)


def _wait_for_app(reader, path: str, timeout: float | None) -> dict | None:
    """The app at `path` once it is running, window or not: a read resolves its window when needed."""
    deadline = pinning.now() + (DEFAULT_APP_WAIT_IN_SECONDS if timeout is None else timeout)
    while True:
        record = running_app(reader, path)
        if record and record.get("pid"):
            return record
        if pinning.now() >= deadline:
            return None
        reader.pump(0.05)


def _bind(reader, record) -> Target:
    window, number = window_of(reader, int(record["pid"]))
    pinned = Target(pid=int(record["pid"]), bundle_id=str(record.get("bundle_id") or ""),
                    path=str(record.get("path") or ""), name=str(record.get("name") or ""),
                    window=window, window_number=number)
    global _PINNED, _READER, _CLOSED, _WINDOWLESS_SINCE
    with _LOCK:
        _PINNED, _READER, _CLOSED = pinned, reader, False
        _WINDOWLESS_SINCE = None if window is not None else pinning.now()
    return pinned


def _within_grace() -> bool:
    since = _WINDOWLESS_SINCE
    if since is None:
        return False
    return pinning.now() - since < _grace_in_seconds()


def _grace_in_seconds() -> float:
    from .fast import config
    return float((config().get("background") or {}).get("window_grace_s", DEFAULT_WINDOW_GRACE_IN_SECONDS))
