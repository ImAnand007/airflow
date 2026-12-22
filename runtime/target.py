from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from . import handover, pinning, successor
from . import targetwindow
from .liveapps import app_exited, running_app, window_is_live

if TYPE_CHECKING:
    from .actions import Action
    from .snapshot import Snapshot

WINDOW_CLOSED = "its window was closed"
DEFAULT_WINDOW_GRACE_IN_SECONDS = 0.8
DEFAULT_APP_WAIT_IN_SECONDS = 3.0


@dataclass(frozen=True)
class Target:
    """The app one command is working in: the window it was pinned to is kept while it answers."""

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
        """Whether the app is still the command's target: its window answers, another of its
        windows does, or it was opened without one and is still within the wait for one."""
        if self.window is None:
            if _within_grace():
                return not app_exited(reader, self.pid)
            window, _ = targetwindow.window_of(reader, self.pid)
            return window is not None and window_is_live(reader, window)
        if window_is_live(reader, self.window):
            return True
        other, _ = targetwindow.window_of(reader, self.pid)
        return other is not None and window_is_live(reader, other)

    def in_front(self, reader) -> bool:
        """Whether its app is the one the system has in front now."""
        front = actual_front(reader)
        return bool(front) and int(front.get("pid") or 0) == self.pid

    def with_window(self, reader) -> Target:
        """This target with the window it has now, for a delivery to its process."""
        window, number = targetwindow.window_now(reader, self.pid)
        return replace(self, window=window, window_number=number)

    def bring_forward(self, reader, timeout: float = 1.0, *,
                      can_activate: Callable[[], bool] | None = None) -> bool:
        """Bring its app forward, raising its current window, and say whether it got there."""
        window = None if can_activate else targetwindow.refresh_window(reader, self.pid)
        try:
            ax = reader.ax
            application = ax.app_element(self.pid)
            if can_activate is not None and not can_activate():
                return False
            ax.set_attr(application, "AXFrontmost", True)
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
            if can_activate is not None and not can_activate():
                return False
            reader.pump(min(0.05, max(0.0, deadline - time.monotonic())))
        return self.in_front(reader)


_LOCK = threading.RLock()
_PINNED: Target | None = None
_READER: object | None = None
_CLOSED = False
_CLOSED_APP: Target | None = None
_WINDOWLESS_SINCE: float | None = None


def current() -> Target | None:
    """The target of the command being carried out, or None."""
    with _LOCK:
        return _PINNED


def window_closed() -> bool:
    """Whether the command's target window was seen to disappear."""
    with _LOCK:
        return _CLOSED


def closed_app() -> Target | None:
    """The app whose window closed, kept so a key with no element can still be addressed to it."""
    with _LOCK:
        return _CLOSED_APP


def keep_app_as_target() -> None:
    """The command's window is gone but its app still takes the command's keys: make it the target
    again, so what follows stays addressed to that app and a new window it opens is followed."""
    global _PINNED, _CLOSED, _CLOSED_APP
    with _LOCK:
        _PINNED, _CLOSED, _CLOSED_APP = _PINNED or _CLOSED_APP, False, None


def clear() -> None:
    """Forget the target: the command it belonged to is over."""
    global _PINNED, _READER, _CLOSED, _CLOSED_APP, _WINDOWLESS_SINCE
    with _LOCK:
        _PINNED, _READER, _CLOSED, _CLOSED_APP, _WINDOWLESS_SINCE = None, None, False, None, None
        successor.forget()
        handover.forget()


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


def expect(action: Action, snapshot: Snapshot | None, reader: object, is_stopped: Callable[[], bool]) -> None:
    """Note what the action about to run may do to the app and the window of the command."""
    successor.expect(action, snapshot, is_stopped)
    handover.expect(action, current(), reader)


def pinned_front(reader) -> dict | None:
    """The app a read answers: the pinned one while its window lives, else None."""
    pinned = current()
    if pinned is None:
        return None
    if (opened := handover.opened_app(reader, pinned)) is not None:
        pinned = _bind(reader, opened)
    if pinned.is_alive(reader):
        successor.found()
        return pinned.application()
    if successor.goes_on(reader, pinned):
        return pinned.application()
    mark_closed()
    return None


def mark_closed() -> None:
    """Unpin a target whose window is gone, remembering why the command has to stop."""
    global _PINNED, _READER, _CLOSED, _CLOSED_APP
    with _LOCK:
        _CLOSED_APP, _PINNED, _READER = _PINNED or _CLOSED_APP, None, None
        _CLOSED = True


def keep_window(pid: int, window: object, number: int | None) -> None:
    """Keep the window a lookup found on the pinned target, when it is that target's app."""
    global _PINNED, _WINDOWLESS_SINCE
    with _LOCK:
        pinned = _PINNED
        if pinned is None or pinned.pid != int(pid) or window is None:
            return
        _WINDOWLESS_SINCE = None
        if pinned.window != window or pinned.window_number != number:
            _PINNED = replace(pinned, window=window, window_number=number)


def move(reader, path: str) -> Target | None:
    """Make the running app at `path` the target; a move that finds no app keeps the previous one.
    With background work off nothing is pinned, so reads follow the app actually in front."""
    if not is_enabled():
        clear()
        return None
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


def move_within(reader, path: str, should_stop) -> Target | None:
    """Make the running app at `path` the target once it runs, within the wait for one: None when
    it does not start, which leaves the previous target in place."""
    deadline = pinning.now() + DEFAULT_APP_WAIT_IN_SECONDS
    while True:
        moved = move(reader, path)
        if moved is not None:
            return moved
        if should_stop() or pinning.now() >= deadline:
            return None
        reader.pump(0.05)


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
    window, number = targetwindow.window_of(reader, int(record["pid"]))
    pinned = Target(pid=int(record["pid"]), bundle_id=str(record.get("bundle_id") or ""),
                    path=str(record.get("path") or ""), name=str(record.get("name") or ""),
                    window=window, window_number=number)
    global _PINNED, _READER, _CLOSED, _CLOSED_APP, _WINDOWLESS_SINCE
    with _LOCK:
        _PINNED, _READER, _CLOSED = pinned, reader, False
        _CLOSED_APP = None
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
