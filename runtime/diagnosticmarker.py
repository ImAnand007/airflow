from __future__ import annotations

import os
import stat

from .privatelog import is_owned_regular

MARKER_NAME = "debug.active"
ACTIVE_WINDOW_SECONDS = 10.0
MARKER_MODE = 0o600
GROUP_OR_OTHER_WRITE_BITS = stat.S_IWGRP | stat.S_IWOTH


def is_active(folder: str, now: float) -> bool:
    """Return whether the folder holds a fresh private opt-in debug marker."""
    marker = _entry(os.path.join(folder, MARKER_NAME))
    if marker is None or not _is_fresh_marker(marker, now):
        return False

    directory = _entry(folder)

    return directory is not None and _is_private_directory(directory)


def _entry(path: str) -> os.stat_result | None:
    try:
        return os.lstat(path)
    except OSError:
        return None


def _is_fresh_marker(marker: os.stat_result, now: float) -> bool:
    if not is_owned_regular(marker) or marker.st_size != 0:
        return False
    if stat.S_IMODE(marker.st_mode) != MARKER_MODE:
        return False

    age = now - marker.st_mtime

    return 0.0 <= age <= ACTIVE_WINDOW_SECONDS


def _is_private_directory(directory: os.stat_result) -> bool:
    if not stat.S_ISDIR(directory.st_mode):
        return False

    getuid = getattr(os, "getuid", None)
    if getuid is not None and directory.st_uid != getuid():
        return False

    if os.name != "posix":
        return True

    return directory.st_mode & GROUP_OR_OTHER_WRITE_BITS == 0
