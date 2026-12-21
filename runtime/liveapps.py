from __future__ import annotations

import os

from vendor.opendive.mac import tree as T

AX_INVALID_ELEMENT = -25202


def same_app_path(left: str, right: str) -> bool:
    """Whether two app paths name the same bundle."""
    if not left or not right:
        return False
    return os.path.realpath(left) == os.path.realpath(right)


def running_app(reader, path: str) -> dict | None:
    """The running app at a bundle path, or None when it is not running.

    Found first through the process ids that own a window on the screen now, which the workspace's
    app list only refreshes on the main thread's run loop, then through that list, so an app that
    has not shown a window yet is found too.
    """
    if callable(getattr(reader, "app_by_pid", None)):
        found = _running_app_by_owner_pid(reader, path)
        if found is not None:
            return found
    return _running_app_in_the_list(reader, path)


def window_infos() -> list:
    """Every window the window manager knows, as Quartz gives them: the one place the platform's
    window list is asked directly."""
    import Quartz
    return list(Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionAll, Quartz.kCGNullWindowID) or [])


def backend_of(reader):
    """The accessibility backend under the reader's pinned-window wrapper, when there is one."""
    return getattr(reader.ax, "ax", reader.ax)


def window_is_live(reader, window) -> bool:
    """Whether a window element still answers: a busy app that does not answer in time keeps it,
    only an element the system calls invalid is gone."""
    try:
        ax = backend_of(reader)
        if ax.attr_raw(window, "AXRole") is not None:
            return True
        error = getattr(ax, "last_error", None)
    except Exception:  # noqa: BLE001  an unreadable window is not evidence that it is gone
        return False
    return error is not None and error != AX_INVALID_ELEMENT


def app_exited(reader, pid: int) -> bool:
    """Whether the system says the app's own element is gone: the one answer that means the process
    exited, not merely that it is busy."""
    try:
        ax = backend_of(reader)
        if ax.attr_raw(ax.app_element(int(pid)), "AXRole") is not None:
            return False
        return getattr(ax, "last_error", None) == AX_INVALID_ELEMENT
    except Exception:  # noqa: BLE001  an app that cannot be asked is not known to be gone
        return False


def frame_of(reader, window) -> list[float] | None:
    """[x, y, w, h] in screen points of an accessibility window, None when it does not say."""
    try:
        raw = backend_of(reader).attrs(window, ("AXPosition", "AXSize")) or {}
    except Exception:  # noqa: BLE001  a window whose app cannot be asked has no frame
        return None
    return T.frame_of(raw)


def number_by_place(reader, window) -> int | None:
    """The window manager's number of an accessibility window, found by its process and its frame
    among the windows on the screen; None when it cannot be asked or the place names no single one."""
    ax = backend_of(reader)
    try:
        pid = ax.pid_of(window)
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


def _running_app_by_owner_pid(reader, path: str) -> dict | None:
    """The running app at `path`, named by the processes that own a window now and asked by its
    own process id."""
    for pid in _window_owner_pids(reader):
        record = reader.app_by_pid(pid)
        if record and same_app_path(str(record.get("path") or ""), path):
            return record
    return None


def _running_app_in_the_list(reader, path: str) -> dict | None:
    """The running app at `path` from a reader that gives its list of apps (a fake, or a live
    host)."""
    try:
        records = reader.running_apps() or ()
    except Exception:  # noqa: BLE001  a reader that cannot list its apps names no running one
        return None
    return next((record for record in records if same_app_path(str(record.get("path") or ""), path)), None)


def _window_owner_pids(reader) -> list[int]:
    """The processes that own a window now: asked of the reader when it can say, else of the
    window manager directly."""
    ask = getattr(reader, "window_owner_pids", None)
    if callable(ask):
        return list(ask())
    try:
        infos = window_infos()
    except Exception:  # noqa: BLE001  no window list names no process that way
        return []
    return [int(info["kCGWindowOwnerPID"]) for info in infos if info.get("kCGWindowOwnerPID")]
