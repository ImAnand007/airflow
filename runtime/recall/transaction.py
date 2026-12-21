from __future__ import annotations

import errno
import os
import stat
import time
from collections.abc import Iterator
from contextlib import contextmanager

from ..privatelog import is_owned_regular
from . import access, operations, store
from .schema import Fact, Scope

try:
    import fcntl
except ImportError:
    fcntl = None

try:
    import msvcrt
except ImportError:
    msvcrt = None

LOCK_SUFFIX = ".lock"
LOCK_TIMEOUT_SECONDS = 5.0
LOCK_POLL_SECONDS = 0.02
LOCK_BUSY_ERROR = "another process is writing the recall file"
LOCK_UNAVAILABLE_ERROR = "no file locking is available on this platform"
_FILE_MODE = store.FILE_MODE
_DIRECTORY_MODE = store.DIRECTORY_MODE
_LOCK_FLAGS = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)


def remember(fact: Fact, path: str | None = None) -> None:
    """Store or replace one fact, under an exclusive lock on the recall file."""
    access.require_trusted()
    target = _target(path)
    with _exclusive(target):
        facts = store.load(target)
        store.save(operations.remember(facts, fact), target)


def forget(scope: Scope, key: str, path: str | None = None) -> bool:
    """Drop one fact, under an exclusive lock, and say whether there was one."""
    access.require_trusted()
    target = _target(path)
    with _exclusive(target):
        facts = store.load(target)
        kept = operations.forget(facts, scope, key)
        if len(kept) == len(facts):
            return False
        store.save(kept, target)
        return True


def clear(scope: Scope | None = None, path: str | None = None) -> bool:
    """Drop every fact, or every fact of one scope, under a lock, and say whether one was dropped."""
    access.require_trusted()
    target = _target(path)
    with _exclusive(target):
        facts = store.load(target)
        kept = operations.clear(facts, scope)
        if len(kept) == len(facts):
            return False
        store.save(kept, target)
        return True


def _target(path: str | None) -> str:
    target = os.path.expanduser(path) if path else store.default_path()
    if not store.is_safe_target_path(target):
        raise OSError(store.UNSAFE_PATH_ERROR)
    return target


@contextmanager
def _exclusive(target: str) -> Iterator[None]:
    folder = os.path.dirname(os.path.abspath(target))
    _prepare_folder(folder)
    _refuse_unsafe(target)
    lock_path = target + LOCK_SUFFIX
    descriptor = _acquire_lock(lock_path)
    try:
        yield
    finally:
        _release(descriptor, lock_path)


def _prepare_folder(folder: str) -> None:
    store.validate_folder_path(folder)
    try:
        entry = os.lstat(folder)
    except FileNotFoundError:
        os.makedirs(folder, mode=_DIRECTORY_MODE, exist_ok=True)
        store._check_folder(folder)
        return
    if not _is_owned_directory(entry):
        raise OSError(store.UNSAFE_PATH_ERROR)


def _is_owned_directory(entry: os.stat_result) -> bool:
    if not stat.S_ISDIR(entry.st_mode):
        return False
    getuid = getattr(os, "getuid", None)
    return getuid is None or entry.st_uid == getuid()


def _refuse_unsafe(path: str) -> None:
    try:
        entry = os.lstat(path)
    except FileNotFoundError:
        return
    if not is_owned_regular(entry):
        raise OSError(store.UNSAFE_FILE_ERROR)


def _acquire_lock(lock_path: str) -> int:
    deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
    while True:
        descriptor = _open_lock(lock_path)
        if descriptor is None:
            if time.monotonic() >= deadline:
                raise OSError(LOCK_BUSY_ERROR)
            continue
        try:
            locked = _wait_for_lock(descriptor, deadline)
        except BaseException:
            os.close(descriptor)
            raise
        if not locked:
            os.close(descriptor)
            raise OSError(LOCK_BUSY_ERROR)
        try:
            is_current = _is_current_lock(lock_path, _file_identity(descriptor))
        except BaseException:
            _unlock_and_close(descriptor)
            raise
        if is_current:
            return descriptor
        _unlock_and_close(descriptor)


def _open_lock(lock_path: str) -> int | None:
    _refuse_unsafe(lock_path)
    try:
        descriptor = os.open(lock_path, _LOCK_FLAGS, _FILE_MODE)
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise OSError(store.UNSAFE_FILE_ERROR) from error
        raise
    try:
        metadata = os.fstat(descriptor)
        if metadata.st_nlink == 0 and stat.S_ISREG(metadata.st_mode):
            os.close(descriptor)
            return None
        if not is_owned_regular(metadata):
            raise OSError(store.UNSAFE_FILE_ERROR)
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


def _wait_for_lock(descriptor: int, deadline: float) -> bool:
    while not _try_lock(descriptor):
        if time.monotonic() >= deadline:
            return False
        time.sleep(LOCK_POLL_SECONDS)
    return True


def _file_identity(descriptor: int) -> tuple[int, int]:
    metadata = os.fstat(descriptor)
    return metadata.st_dev, metadata.st_ino


def _is_current_lock(lock_path: str, identity: tuple[int, int]) -> bool:
    try:
        entry = os.lstat(lock_path)
    except FileNotFoundError:
        return False
    if not is_owned_regular(entry):
        return False
    return (entry.st_dev, entry.st_ino) == identity


def _try_lock(descriptor: int) -> bool:
    if fcntl is not None:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True
    if msvcrt is not None:
        try:
            msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    raise OSError(LOCK_UNAVAILABLE_ERROR)


def _release(descriptor: int, lock_path: str) -> None:
    if os.name == "nt":
        _close_and_remove_lock(descriptor, lock_path)
        return
    try:
        _remove_lock(lock_path, _file_identity(descriptor))
    finally:
        _unlock_and_close(descriptor)


def _close_and_remove_lock(descriptor: int, lock_path: str) -> None:
    try:
        identity = _file_identity(descriptor)
    finally:
        _unlock_and_close(descriptor)
    _remove_lock(lock_path, identity)


def _remove_lock(lock_path: str, identity: tuple[int, int]) -> None:
    if not _is_current_lock(lock_path, identity):
        return
    try:
        os.unlink(lock_path)
    except FileNotFoundError:
        return


def _unlock_and_close(descriptor: int) -> None:
    try:
        _release_lock(descriptor)
    finally:
        os.close(descriptor)


def _release_lock(descriptor: int) -> None:
    if fcntl is not None:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        return
    if msvcrt is not None:
        os.lseek(descriptor, 0, os.SEEK_SET)
        msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
