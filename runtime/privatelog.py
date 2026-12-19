from __future__ import annotations

import json
import os
import stat

from . import environment

DIRECTORY_MODE = 0o700
FILE_MODE = 0o600
MAX_LOG_BYTES = 2_000_000
LOG_BACKUPS = 3
LOG_BYTES_CEILING = 100_000_000
LOG_BACKUPS_CEILING = 100

SAFE_OPEN_FLAGS = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
SAFE_OPEN_FLAGS |= getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_BINARY", 0)
_APPEND_FLAGS = SAFE_OPEN_FLAGS | os.O_WRONLY | os.O_APPEND | os.O_CREAT
_SECURE_FLAGS = SAFE_OPEN_FLAGS | os.O_RDONLY


def _log_option(name: str, default: int, ceiling: int) -> int:
    raw = environment.variable(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    if value < 0 or value > ceiling:
        return default
    return value


def _rotation_number(name: str, prefix: str) -> int | None:
    if not name.startswith(prefix):
        return None
    suffix = name[len(prefix):]
    if not suffix or not suffix.isascii() or not suffix.isdigit():
        return None
    try:
        return int(suffix)
    except ValueError:
        return LOG_BACKUPS_CEILING + 1


def is_owned_regular(entry: os.stat_result) -> bool:
    """Whether the entry is a single-link regular file owned by the current user."""
    if not stat.S_ISREG(entry.st_mode) or entry.st_nlink != 1:
        return False
    getuid = getattr(os, "getuid", None)
    return getuid is None or entry.st_uid == getuid()


def _require_owned_regular_if_present(path: str) -> bool:
    try:
        entry = os.lstat(path)
    except FileNotFoundError:
        return False
    if not is_owned_regular(entry):
        raise OSError("unsafe log file")
    return True


def _ensure_directory(folder: str) -> None:
    if not folder:
        raise OSError("unsafe log directory")
    folder = os.path.normpath(folder)
    try:
        entry = os.lstat(folder)
    except FileNotFoundError:
        _create_directory(folder)
        return
    if not stat.S_ISDIR(entry.st_mode):
        raise OSError("unsafe log directory")


def _create_directory(folder: str) -> None:
    parent = os.path.dirname(folder)
    if parent and parent != folder and not os.path.exists(parent):
        _create_directory(parent)
    try:
        os.mkdir(folder, DIRECTORY_MODE)
    except FileExistsError:
        pass
    if not stat.S_ISDIR(os.lstat(folder).st_mode):
        raise OSError("unsafe log directory")


def _open_private(path: str, flags: int) -> int:
    _require_owned_regular_if_present(path)
    descriptor = os.open(path, flags, FILE_MODE)
    try:
        if not is_owned_regular(os.fstat(descriptor)):
            raise OSError("unsafe log file")
        fchmod = getattr(os, "fchmod", None)
        if fchmod is not None:
            fchmod(descriptor, FILE_MODE)
    except OSError:
        os.close(descriptor)
        raise
    return descriptor


def _tighten_regular(path: str) -> None:
    os.close(_open_private(path, _SECURE_FLAGS))


def _write_all(descriptor: int, data: bytes) -> None:
    with os.fdopen(descriptor, "ab", closefd=False) as file:
        file.write(data)


def _append_to_file(path: str, data: bytes) -> None:
    maximum_bytes = _log_option("LOG_MAX_BYTES", MAX_LOG_BYTES, LOG_BYTES_CEILING)
    backups = _log_option("LOG_BACKUPS", LOG_BACKUPS, LOG_BACKUPS_CEILING)
    directory, name = os.path.split(path)
    descriptor = _open_private(path, _APPEND_FLAGS)
    try:
        size = os.fstat(descriptor).st_size
        _remove_stale_rotations(directory, name, backups)
        if size > 0 and size + len(data) > max(1, maximum_bytes):
            os.close(descriptor)
            descriptor = -1
            _rotate(path, backups)
            descriptor = _open_private(path, _APPEND_FLAGS)
        _write_all(descriptor, data)
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def _shift_regular(source: str, destination: str) -> None:
    if not _require_owned_regular_if_present(source):
        return
    _require_owned_regular_if_present(destination)
    _tighten_regular(source)
    os.replace(source, destination)


def _rotate(path: str, backups: int) -> None:
    if backups <= 0:
        if _require_owned_regular_if_present(path):
            os.remove(path)
        return
    for number in range(backups - 1, 0, -1):
        _shift_regular(f"{path}.{number}", f"{path}.{number + 1}")
    _require_owned_regular_if_present(f"{path}.1")
    if _require_owned_regular_if_present(path):
        _tighten_regular(path)
        os.replace(path, f"{path}.1")


def _remove_stale_rotation(path: str) -> None:
    try:
        if is_owned_regular(os.lstat(path)):
            os.remove(path)
    except OSError:
        return


def _remove_stale_rotations(folder: str, name: str, backups: int) -> None:
    prefix = name + "."
    try:
        entries = os.listdir(folder)
    except OSError:
        return

    for entry_name in entries:
        number = _rotation_number(entry_name, prefix)
        if number is None or number <= backups:
            continue

        _remove_stale_rotation(os.path.join(folder, entry_name))


def append_jsonl(path: str, payload: dict[str, object]) -> None:
    """Append one JSON row to a private log, rotating it and ignoring logging failures."""
    try:
        raw_name = os.path.basename(path)
        if not raw_name or raw_name in (".", ".."):
            raise OSError("unsafe log path")
        canonical_path = os.path.normpath(path)
        folder = os.path.dirname(canonical_path) or "."
        name = os.path.basename(canonical_path)
        data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        _ensure_directory(folder)
        _append_to_file(os.path.join(folder, name), data)
    except (OSError, TypeError, ValueError):
        return
