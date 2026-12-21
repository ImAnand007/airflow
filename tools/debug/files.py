from __future__ import annotations

import os
import stat
from pathlib import Path

_OPEN_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
_OPEN_FLAGS |= getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_BINARY", 0)


def close_descriptor(descriptor: int) -> bool:
    """Close a file descriptor and report whether it closed cleanly."""
    try:
        os.close(descriptor)
    except OSError:
        return False
    return True


def is_current_user(entry: os.stat_result) -> bool:
    """Whether the entry belongs to the process user or the platform has no user ids."""
    getuid = getattr(os, "getuid", None)
    return getuid is None or entry.st_uid == getuid()


def is_owned_regular(entry: os.stat_result) -> bool:
    """Whether the entry is a single-link regular file owned by the current user."""
    return stat.S_ISREG(entry.st_mode) and entry.st_nlink == 1 and is_current_user(entry)


def is_safe_directory(path: Path) -> bool:
    """Whether the path is a real directory owned by the current user."""
    try:
        entry = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(entry.st_mode) and is_current_user(entry)


def open_owned_regular(path: Path) -> tuple[int, os.stat_result] | None:
    """Open a safe regular file without following links, returning its descriptor and stat."""
    try:
        before = os.lstat(path)
        if not is_owned_regular(before):
            return None
        descriptor = os.open(path, _OPEN_FLAGS)
    except OSError:
        return None
    try:
        after = os.fstat(descriptor)
    except OSError:
        close_descriptor(descriptor)
        return None
    if not is_owned_regular(after) or (after.st_dev, after.st_ino) != (before.st_dev, before.st_ino):
        close_descriptor(descriptor)
        return None
    return descriptor, after
