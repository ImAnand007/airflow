from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from vendor.opendive.mac import tree as T

from . import pinning
from .liveapps import running_app, window_infos

WINDOW_CLOSED = "its window was closed"
AX_INVALID_ELEMENT = -25202


@dataclass(frozen=True)
class Target:
    """The app and the window one command is working in."""

    pid: int
    bundle_id: str
    path: str
    name: str
    window: object
    window_number: int | None = None

    def application(self) -> dict:
        """The app as a read answers it while this target is pinned."""
        return {"name": self.name, "bundle_id": self.bundle_id, "pid": self.pid, "path": self.path,
                "regular": True, "via": "target"}

    def is_alive(self, reader) -> bool:
        """Whether its window is still there.

        A busy app that does not answer in time also reads as None, and that keeps the pin. Only
        an element the system calls invalid, or a reader that cannot tell them apart, means the
        window is gone.
        """
        if self.window is None:
            return False
        if reader.ax.attr_raw(self.window, "AXRole") is not None:
            return True
        error = getattr(reader.ax, "last_error", None)
        if error is None:
            return False
        return error != AX_INVALID_ELEMENT

    def in_front(self, reader) -> bool:
        """Whether its app is the one the system has in front now, with its window the app's
        front one: another window of the same app covers it."""
        front = actual_front(reader)
        if not front or int(front.get("pid") or 0) != self.pid:
            return False

        return self._is_front_window(reader)

    def _is_front_window(self, reader) -> bool:
        """Whether the app's real focused window is this one; unknown counts as not."""
        window = real_focused_window(reader, self.pid)
        if window is None:
            return False

        if self.window_number is not None:
            number = window_number(reader, window)
            if number is not None:
                return number == self.window_number

        return window == self.window

    def bring_forward(self, reader, timeout: float = 1.0) -> bool:
        """Bring its window to the front, and say whether it got there."""
        try:
            ax = reader.ax
            ax.set_attr(ax.app_element(self.pid), "AXFrontmost", True)
            ax.AS.AXUIElementPerformAction(self.window, "AXRaise")
            ax.set_attr(self.window, "AXMain", True)
            ax.set_attr(self.window, "AXFocused", True)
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
    global _PINNED, _READER, _CLOSED
    with _LOCK:
        _PINNED, _READER, _CLOSED = None, None, False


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
    """Whether a target is pinned and is not known to be in front; unknown counts as behind."""
    pinned = current()
    if pinned is None or not is_enabled():
        return False
    return not pinned.in_front(reader)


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
    """The app a read answers: the pinned one while its window lives, else None."""
    pinned = current()
    if pinned is None:
        return None
    if pinned.is_alive(reader):
        return pinned.application()
    mark_closed()
    return None


def mark_closed() -> None:
    """Unpin a target whose window is gone, remembering why the command has to stop."""
    global _PINNED, _READER, _CLOSED
    with _LOCK:
        _PINNED, _READER = None, None
        _CLOSED = True


def window_of(reader, pid: int) -> tuple[object | None, int | None]:
    """The app's focused window (else its main one) and the number the system gives it."""
    try:
        app = reader.ax.app_element(pid)
        window = reader.ax.attr_raw(app, "AXFocusedWindow") or reader.ax.attr_raw(app, "AXMainWindow")
        if window is None:
            windows = reader.ax.attr_raw(app, "AXWindows") or ()
            window = windows[0] if len(windows) else None
    except Exception:
        return None, None
    if window is None:
        return None, None
    return window, window_number(reader, window)


def real_focused_window(reader, pid: int) -> object | None:
    """The window an app really has focused now.

    The reader answers the pinned window for AXFocusedWindow while a command has a target, so
    that a read shows it even when another window covers it; this asks the backend under that
    wrapper, which is the only way to tell whether the pinned window is the app's front one.
    """
    backend = getattr(reader.ax, "ax", reader.ax)
    try:
        return backend.attr_raw(backend.app_element(int(pid)), "AXFocusedWindow")
    except Exception:  # noqa: BLE001  an app that cannot be asked has no focused window
        return None


def window_number(reader, window) -> int | None:
    """The number the window manager uses for a window: the one the app reports, else the one of
    the only window of its process that is in the same place (most apps report none)."""
    try:
        number = reader.ax.attr(window, "AXWindowNumber")
        return int(number)
    except (AttributeError, TypeError, ValueError):
        return number_by_place(reader, window)


def frame_of(reader, window) -> list[float] | None:
    """[x, y, w, h] in screen points of an accessibility window, None when it does not say."""
    try:
        raw = reader.ax.attrs(window, ("AXPosition", "AXSize")) or {}
    except Exception:  # noqa: BLE001  a window whose app cannot be asked has no frame
        return None
    return T.frame_of(raw)


def number_by_place(reader, window) -> int | None:
    """The window manager's number of an accessibility window, found by its process and its frame
    among the windows on the screen; None when it cannot be asked or the place names no single one."""
    try:
        pid = reader.ax.pid_of(window)
        frame = frame_of(reader, window)
        if pid is None or frame is None:
            return None
        infos = window_infos()
    except Exception:  # noqa: BLE001  a window that is not the system's (a test's, a dead one) has no number
        return None
    return the_one_at((round(frame[0]), round(frame[1]), round(frame[2]), round(frame[3])), int(pid), infos)


def the_one_at(frame: tuple, pid: int, infos) -> int | None:
    """Of the system's windows, the number of the only normal one of `pid` whose bounds are `frame`."""
    found = []
    for info in infos:
        if info.get("kCGWindowOwnerPID") != pid or info.get("kCGWindowLayer") != 0:
            continue
        b = info.get("kCGWindowBounds") or {}
        if (round(b.get("X", 0)), round(b.get("Y", 0)), round(b.get("Width", 0)), round(b.get("Height", 0))) == frame:
            found.append(int(info.get("kCGWindowNumber")))
    return found[0] if len(found) == 1 else None


def pin(reader, app_path: str | None = None, timeout: float | None = None) -> Target | None:
    """Make the app the command is about the target, waiting for an opened app to appear."""
    if not is_enabled():
        clear()
        return None

    return pin_window(reader, app_path, timeout)


def pin_window(reader, app_path: str | None = None, timeout: float | None = None) -> Target | None:
    """Bind an enabled command to the window identified by its reader."""
    clear()
    if app_path:
        record, window, number = _wait_for_window(reader, app_path, timeout)
    else:
        record = actual_front(reader)
        window, number = window_of(reader, int(record["pid"])) if record and record.get("pid") else (None, None)

    if not record or not record.get("pid") or window is None:
        return None

    pinned = Target(pid=int(record["pid"]), bundle_id=str(record.get("bundle_id") or ""),
                    path=str(record.get("path") or ""), name=str(record.get("name") or ""),
                    window=window, window_number=number)
    global _PINNED, _READER
    with _LOCK:
        _PINNED, _READER = pinned, reader
    return pinned


def _wait_for_window(reader, app_path: str, timeout: float | None) -> tuple[dict | None, object | None, int | None]:
    deadline = pinning.now() + (pinning.wait_in_seconds() if timeout is None else timeout)
    while True:
        record = running_app(reader, app_path)
        if record and record.get("pid"):
            window, number = window_of(reader, int(record["pid"]))
            if window is not None:
                return record, window, number
        if pinning.now() >= deadline:
            return record, None, None
        reader.pump(0.05)
