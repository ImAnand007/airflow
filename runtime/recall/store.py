from __future__ import annotations

import errno
import json
import os
import stat
import sys
import tempfile
from collections.abc import Callable
from typing import Protocol

from .. import environment, support
from ..privatelog import is_owned_regular
from . import access, records
from .limits import MAX_FACTS, MAX_FILE_BYTES
from .records import CORRUPT_FILE_ERROR, VERSION as VERSION
from .schema import Fact, fact_for

FILE_NAME = "recall.json"
FILE_MODE = 0o600
DIRECTORY_MODE = 0o700
UNSAFE_FILE_ERROR = "unsafe recall file"
UNSAFE_PATH_ERROR = "unsafe recall path"
TOO_LARGE_ERROR = "recall file is too large"
REPLACED_ATTEMPTS = 20                       # a file with no links was replaced while it was looked at: look again
_SYSTEM_SYMLINK_PREFIXES = ("/tmp", "/var", "/etc")
_GROUP_OR_WORLD_WRITE_BITS = stat.S_IWGRP | stat.S_IWOTH
_READ_FLAGS = (
    os.O_RDONLY
    | getattr(os, "O_NOFOLLOW", 0)
    | getattr(os, "O_NONBLOCK", 0)
    | getattr(os, "O_CLOEXEC", 0)
    | getattr(os, "O_BINARY", 0)
)


class _PathModule(Protocol):
    sep: str
    altsep: str | None

    def basename(self, path: str) -> str: ...

    def splitdrive(self, path: str) -> tuple[str, str]: ...

    def isabs(self, path: str) -> bool: ...

    def join(self, path: str, *parts: str) -> str: ...


def default_path() -> str:
    """Where recall lives when no path is given: FREEFALL_RECALL, else the app-support file."""
    chosen = environment.variable("RECALL")
    return os.path.expanduser(chosen) if chosen else support.user_file(FILE_NAME)


def load(path: str | None = None) -> list[Fact]:
    """The stored facts, or [] when the file is missing, raising OSError when unsafe or corrupt."""
    target = resolve_target(path)
    check_folder(os.path.dirname(os.path.abspath(target)))
    try:
        entry = os.lstat(target)
    except FileNotFoundError:
        return []
    if not is_owned_regular(entry):
        raise OSError(UNSAFE_FILE_ERROR)
    return records.parse(_read_text(target))


def save(facts: list[Fact], path: str | None = None) -> None:
    """Write the facts in one atomic owner-only file, refusing links and invalid facts."""
    access.require_trusted()
    target = resolve_target(path)
    text = _serialized(records.encode(_normalized(facts)))
    write_private(target, text.encode("utf-8"))


def is_safe_target_path(path: str, path_module: _PathModule | None = None) -> bool:
    """Whether a path names a file without parent segments or unsafe basenames."""
    module = path_module or os.path
    name = module.basename(path)
    if not name or name in (".", ".."):
        return False

    drive, tail = module.splitdrive(path)
    if drive and not module.isabs(path):
        return False

    return ".." not in _split_segments(tail, module)


def validate_folder_path(folder: str) -> None:
    """Refuse parent segments, non-directory ancestors and redirecting symlinks."""
    if not os.path.isabs(folder) or ".." in _split_segments(folder):
        raise OSError(UNSAFE_PATH_ERROR)
    for prefix in _path_prefixes(folder):
        _validate_ancestor(prefix)


def _split_segments(path: str, path_module: _PathModule | None = None) -> list[str]:
    module = path_module or os.path
    normalized = path
    if module.altsep:
        normalized = normalized.replace(module.altsep, module.sep)
    return normalized.split(module.sep)


def _path_prefixes(path: str, path_module: _PathModule | None = None) -> list[str]:
    module = path_module or os.path
    drive, tail = module.splitdrive(path)
    separators = _split_segments(tail, module)
    prefixes: list[str] = []
    current = drive + module.sep
    for part in separators:
        if not part:
            continue
        current = module.join(current, part)
        prefixes.append(current)
    return prefixes


def _validate_ancestor(prefix: str) -> None:
    try:
        entry = os.lstat(prefix)
    except FileNotFoundError:
        return
    if stat.S_ISLNK(entry.st_mode):
        if not _is_system_symlink(prefix):
            raise OSError(UNSAFE_PATH_ERROR)
        return
    if not stat.S_ISDIR(entry.st_mode):
        raise OSError(UNSAFE_PATH_ERROR)


def _is_system_symlink(path: str) -> bool:
    if sys.platform != "darwin" or path not in _SYSTEM_SYMLINK_PREFIXES:
        return False
    try:
        destination = os.readlink(path)
    except OSError:
        return False
    resolved = os.path.normpath(os.path.join(os.path.dirname(path), destination))
    return resolved == os.path.join("/private", path.lstrip("/"))


def resolve_target(path: str | None) -> str:
    """Expand the requested recall path and refuse parent segments or unsafe basenames."""
    target = os.path.expanduser(path) if path else default_path()
    if not is_safe_target_path(target):
        raise OSError(UNSAFE_PATH_ERROR)
    return target


def check_folder(folder: str) -> None:
    """Refuse a folder with unsafe ancestors or an existing folder the owner does not control."""
    validate_folder_path(folder)
    try:
        entry = os.lstat(folder)
    except FileNotFoundError:
        return
    require_owned_directory(entry)


def prepare_folder(folder: str) -> None:
    """Create the recall folder when missing and refuse one the owner does not control."""
    validate_folder_path(folder)
    try:
        entry = os.lstat(folder)
    except FileNotFoundError:
        os.makedirs(folder, mode=DIRECTORY_MODE, exist_ok=True)
        entry = os.lstat(folder)
    require_owned_directory(entry)


def require_owned_directory(entry: os.stat_result) -> None:
    """Refuse a folder that is not an owner-controlled directory with no group or world write."""
    if not _is_owned_directory(entry):
        raise OSError(UNSAFE_PATH_ERROR)


def _is_owned_directory(entry: os.stat_result) -> bool:
    if not stat.S_ISDIR(entry.st_mode):
        return False
    getuid = getattr(os, "getuid", None)
    if getuid is not None and entry.st_uid != getuid():
        return False
    if os.name != "posix":
        return True
    return entry.st_mode & _GROUP_OR_WORLD_WRITE_BITS == 0


def refuse_unsafe_file(path: str, look: Callable[[str], os.stat_result] = os.lstat) -> None:
    """Refuse an existing target that is not an owned regular file with one link."""
    for _ in range(REPLACED_ATTEMPTS):
        try:
            entry = look(path)
        except FileNotFoundError:
            return
        if entry.st_nlink:
            break
    if not is_owned_regular(entry):
        raise OSError(UNSAFE_FILE_ERROR)


def read_private(path: str, maximum_bytes: int, open_file: Callable[[str, int], int] = os.open) -> bytes:
    """The bytes of an owned regular file, refusing links and anything longer than the limit."""
    descriptor = _open_current(path, open_file)
    try:
        metadata = os.fstat(descriptor)
        if not is_owned_regular(metadata):
            raise OSError(UNSAFE_FILE_ERROR)
        if metadata.st_size > maximum_bytes:
            raise OSError(TOO_LARGE_ERROR)
        with os.fdopen(descriptor, "rb") as file:
            descriptor = -1
            payload = file.read(maximum_bytes + 1)
    finally:
        if descriptor >= 0:
            os.close(descriptor)
    if len(payload) > maximum_bytes:
        raise OSError(TOO_LARGE_ERROR)
    return payload


def _open_current(path: str, open_file: Callable[[str, int], int]) -> int:
    """Open the file a path names now, and not one that was replaced right after it was opened."""
    for _ in range(REPLACED_ATTEMPTS):
        try:
            descriptor = open_file(path, _READ_FLAGS)
        except OSError as error:
            if error.errno == errno.ELOOP:
                raise OSError(UNSAFE_FILE_ERROR) from error
            raise
        if os.fstat(descriptor).st_nlink:
            return descriptor
        os.close(descriptor)

    raise OSError(UNSAFE_FILE_ERROR)


def _read_text(path: str) -> str:
    try:
        return read_private(path, MAX_FILE_BYTES).decode("utf-8")
    except UnicodeDecodeError as error:
        raise OSError(CORRUPT_FILE_ERROR) from error


def _normalized(facts: list[Fact]) -> list[Fact]:
    prepared: list[Fact] = []
    for fact in facts:
        if not isinstance(fact, Fact):
            raise ValueError("recall only stores facts")
        clean_fact = fact_for(fact.scope, fact.key, fact.value)
        kept = [saved for saved in prepared if saved.scope != clean_fact.scope or saved.key != clean_fact.key]
        prepared = [*kept, clean_fact]
    if len(prepared) > MAX_FACTS:
        raise ValueError(f"recall holds at most {MAX_FACTS} facts")
    return prepared


def _serialized(payload: dict[str, object]) -> str:
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if len(text.encode("utf-8")) > MAX_FILE_BYTES:
        raise ValueError(TOO_LARGE_ERROR)
    return text


def write_private(path: str, content: bytes) -> None:
    """Replace a file with this content in one atomic step, readable by its owner only."""
    folder = os.path.dirname(os.path.abspath(path))
    prepare_folder(folder)
    refuse_unsafe_file(path)
    descriptor, temporary = tempfile.mkstemp(dir=folder, prefix=".recall-", suffix=".json")
    try:
        _fill_temporary(descriptor, temporary, content)
        os.replace(temporary, path)
    except BaseException:
        _discard(temporary)
        raise


def _fill_temporary(descriptor: int, temporary: str, content: bytes) -> None:
    with os.fdopen(descriptor, "wb") as file:
        file.write(content)
        file.flush()
        os.fsync(file.fileno())
    os.chmod(temporary, FILE_MODE)


def _discard(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        return
