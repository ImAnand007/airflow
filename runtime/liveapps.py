from __future__ import annotations

import os


def same_app_path(left: str, right: str) -> bool:
    """Whether two app paths name the same bundle."""
    if not left or not right:
        return False
    return os.path.realpath(left) == os.path.realpath(right)


def running_app(reader, path: str) -> dict | None:
    """The running app at a bundle path, or None when it is not running.

    Found through the process ids that own a window on the screen now, and each app is asked by
    its own pid, never through the workspace's app list, which the main thread's run loop only
    refreshes: an app opened by this worker is found this way.
    """
    if callable(getattr(reader, "app_by_pid", None)):
        return _running_app_by_owner_pid(reader, path)
    return _running_app_in_the_list(reader, path)


def window_infos() -> list:
    """Every window the window manager knows, as Quartz gives them: the one place the platform's
    window list is asked directly."""
    import Quartz
    return list(Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionAll, Quartz.kCGNullWindowID) or [])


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
