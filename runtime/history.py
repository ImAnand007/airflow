from __future__ import annotations

import os
import stat

from .privatelog import SAFE_OPEN_FLAGS, is_owned_regular
from .session import LOG

_READ_FLAGS = SAFE_OPEN_FLAGS | os.O_RDONLY


def decisions_path(folder: str | None = None) -> str:
    """Where the decision log sits: beside the session log, or in the folder a test gives."""
    return os.path.join(folder if folder is not None else os.path.dirname(LOG), "decisions.jsonl")


def clear_decisions(folder: str | None = None) -> int:
    """Remove the owner's decision log and its rotations, returning the lines removed."""
    path = decisions_path(folder)
    location, base = os.path.dirname(path) or ".", os.path.basename(path)
    if not _is_safe_directory(location):
        return 0

    entries = 0
    for name in _files(location, base):
        entries += _clear_file(os.path.join(location, name))

    return entries


def _is_safe_directory(folder: str) -> bool:
    try:
        entry = os.lstat(folder)
    except OSError:
        return False

    return stat.S_ISDIR(entry.st_mode)


def _files(folder: str, base: str) -> list[str]:
    try:
        names = os.listdir(folder)
    except OSError:
        return []

    return sorted(name for name in names if name == base or _is_rotation(name, base))


def _is_rotation(name: str, base: str) -> bool:
    prefix = base + "."
    if not name.startswith(prefix):
        return False

    suffix = name[len(prefix):]
    return bool(suffix) and suffix.isascii() and suffix.isdigit()


def _identity(entry: os.stat_result) -> tuple[int, int]:
    return entry.st_dev, entry.st_ino


def _owned_regular_entry(path: str) -> os.stat_result | None:
    try:
        entry = os.lstat(path)
    except OSError:
        return None
    if not is_owned_regular(entry):
        return None

    return entry


def _still_same_file(path: str, initial: os.stat_result) -> bool:
    current = _owned_regular_entry(path)
    return current is not None and _identity(current) == _identity(initial)


def _open_read_only(path: str) -> int | None:
    try:
        return os.open(path, _READ_FLAGS)
    except OSError:
        return None


def _count_lines(descriptor: int) -> int:
    try:
        with os.fdopen(descriptor, "r", encoding="utf-8", errors="replace", closefd=False) as file:
            return sum(1 for line in file if line.strip())
    except OSError:
        return 0


def _read_count(path: str, initial: os.stat_result) -> int | None:
    descriptor = _open_read_only(path)
    if descriptor is None:
        return None

    try:
        entry = os.fstat(descriptor)
        if not is_owned_regular(entry) or _identity(entry) != _identity(initial):
            return None

        return _count_lines(descriptor)
    except OSError:
        return None
    finally:
        os.close(descriptor)


def _clear_file(path: str) -> int:
    initial = _owned_regular_entry(path)
    if initial is None:
        return 0

    count = _read_count(path, initial)
    if count is None or not _still_same_file(path, initial):
        return 0

    try:
        os.remove(path)
    except OSError:
        return 0

    return count
