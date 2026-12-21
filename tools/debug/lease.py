from __future__ import annotations

import errno
import os
import stat
import time
from collections.abc import Callable
from pathlib import Path

from .files import close_descriptor, is_current_user, is_owned_regular, is_safe_directory

MARKER_NAME = "debug.active"
MARKER_MODE = 0o600
LEASE_TTL_SECONDS = 10.0
HEARTBEAT_INTERVAL_SECONDS = 3.0
_ACQUIRE_ATTEMPTS = 3
_CREATE_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
_CREATE_FLAGS |= getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_BINARY", 0)


class LeaseError(Exception):
    pass


class LeaseConflict(LeaseError):
    pass


class LeaseUnsafe(LeaseError):
    pass


class LeaseLost(LeaseError):
    pass


def _is_safe_live_directory(entry: os.stat_result) -> bool:
    if not stat.S_ISDIR(entry.st_mode) or not is_current_user(entry):
        return False
    if os.name != "posix":
        return True
    return (entry.st_mode & 0o022) == 0


def _is_safe_marker(entry: os.stat_result) -> bool:
    if not is_owned_regular(entry) or entry.st_size != 0:
        return False
    if os.name != "posix":
        return True
    return stat.S_IMODE(entry.st_mode) == MARKER_MODE


def _matches_owned_marker(entry: os.stat_result | None, own: os.stat_result) -> bool:
    return (
        entry is not None
        and _is_safe_marker(entry)
        and (entry.st_dev, entry.st_ino) == (own.st_dev, own.st_ino)
    )


class MarkerLease:
    def __init__(self, logs_directory: Path, now: Callable[[], float] = time.time) -> None:
        self._logs_directory = logs_directory
        self._marker = logs_directory / MARKER_NAME
        self._now = now
        self._descriptor: int | None = None
        self._directory_descriptor: int | None = None

    def acquire(self) -> None:
        """Create the marker exclusively, recovering a stale marker after its TTL."""
        directory_descriptor = self._pin_directory()
        try:
            self._lock_directory(directory_descriptor)
            self._descriptor = self._claim_marker(directory_descriptor)
        except BaseException:
            self._close_directory(directory_descriptor)
            raise
        self._directory_descriptor = directory_descriptor

    def refresh(self) -> None:
        """Refresh the marker timestamp after confirming the path still names our file."""
        descriptor = self._descriptor
        if descriptor is None or not self._is_current(descriptor):
            raise LeaseLost
        try:
            self._touch_marker(descriptor, self._directory_descriptor)
        except OSError as error:
            raise LeaseLost from error
        if not self._is_current(descriptor):
            raise LeaseLost

    def release(self) -> None:
        """Remove our own marker if it is still present, then close its descriptor."""
        descriptor = self._descriptor
        self._descriptor = None
        directory_descriptor = self._directory_descriptor
        self._directory_descriptor = None
        if descriptor is None:
            self._close_directory(directory_descriptor)
            return
        try:
            if directory_descriptor is not None:
                self._release_posix(descriptor, directory_descriptor)
            else:
                self._release_portable(descriptor)
        finally:
            self._close_directory(directory_descriptor)

    def _pin_directory(self) -> int | None:
        if os.name != "posix":
            if not is_safe_directory(self._logs_directory):
                raise LeaseUnsafe
            return None
        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
        flags |= getattr(os, "O_CLOEXEC", 0)
        try:
            descriptor = os.open(self._logs_directory, flags)
        except OSError as error:
            raise LeaseUnsafe from error
        try:
            entry = os.fstat(descriptor)
        except OSError as error:
            close_descriptor(descriptor)
            raise LeaseUnsafe from error
        if not _is_safe_live_directory(entry):
            close_descriptor(descriptor)
            raise LeaseUnsafe
        return descriptor

    def _lock_directory(self, directory_descriptor: int | None) -> None:
        if directory_descriptor is None:
            return
        import fcntl

        try:
            fcntl.flock(directory_descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            if error.errno in (errno.EACCES, errno.EAGAIN):
                raise LeaseConflict from error
            raise LeaseUnsafe from error

    def _claim_marker(self, directory_descriptor: int | None) -> int:
        for _ in range(_ACQUIRE_ATTEMPTS):
            descriptor = self._create_exclusive(directory_descriptor)
            if descriptor is not None:
                return descriptor
            if not self._clear_stale(directory_descriptor):
                raise LeaseConflict
        raise LeaseConflict

    def _create_exclusive(self, directory_descriptor: int | None) -> int | None:
        try:
            descriptor = self._open_exclusive(directory_descriptor)
        except FileExistsError:
            return None
        except OSError as error:
            raise LeaseUnsafe from error
        try:
            entry = os.fstat(descriptor)
            if not is_owned_regular(entry):
                raise LeaseUnsafe
            self._stamp_new_marker(descriptor, directory_descriptor)
        except BaseException as error:
            discarded = self._discard_created_marker(descriptor, directory_descriptor)
            close_descriptor(descriptor)
            if not isinstance(error, (OSError, LeaseError)):
                raise
            if not discarded:
                raise LeaseUnsafe from error
            if isinstance(error, LeaseUnsafe):
                raise
            raise LeaseUnsafe from error
        return descriptor

    def _open_exclusive(self, directory_descriptor: int | None) -> int:
        if directory_descriptor is None:
            return os.open(self._marker, _CREATE_FLAGS, MARKER_MODE)
        return os.open(self._marker.name, _CREATE_FLAGS, MARKER_MODE, dir_fd=directory_descriptor)

    def _clear_stale(self, directory_descriptor: int | None) -> bool:
        entry = self._lstat_marker(directory_descriptor)
        if entry is None:
            return True
        if not _is_safe_marker(entry):
            raise LeaseUnsafe
        if self._marker_age(entry) < LEASE_TTL_SECONDS:
            return False
        current = self._lstat_marker(directory_descriptor)
        if current is None:
            return True
        if not _is_safe_marker(current) or (current.st_dev, current.st_ino) != (entry.st_dev, entry.st_ino):
            return False
        if self._marker_age(current) < LEASE_TTL_SECONDS:
            return False
        self._unlink_marker(directory_descriptor)
        return True

    def _is_current(self, descriptor: int) -> bool:
        try:
            own = os.fstat(descriptor)
            entry = self._lstat_marker(self._directory_descriptor)
        except (OSError, LeaseError):
            return False
        return _matches_owned_marker(entry, own)

    def _release_posix(self, descriptor: int, directory_descriptor: int) -> None:
        try:
            try:
                own = os.fstat(descriptor)
            except OSError as error:
                raise LeaseLost from error
            entry = self._lstat_marker(directory_descriptor)
            if _matches_owned_marker(entry, own):
                self._unlink_marker(directory_descriptor)
        finally:
            close_descriptor(descriptor)

    def _release_portable(self, descriptor: int) -> None:
        try:
            try:
                own = os.fstat(descriptor)
            except OSError as error:
                raise LeaseLost from error
        finally:
            close_descriptor(descriptor)
        entry = self._lstat_marker(None)
        if _matches_owned_marker(entry, own):
            self._unlink_marker(None)

    def _lstat_marker(self, directory_descriptor: int | None) -> os.stat_result | None:
        try:
            if directory_descriptor is None:
                return os.lstat(self._marker)
            return os.lstat(self._marker.name, dir_fd=directory_descriptor)
        except FileNotFoundError:
            return None
        except OSError as error:
            raise LeaseUnsafe from error

    def _unlink_marker(self, directory_descriptor: int | None) -> None:
        try:
            if directory_descriptor is None:
                os.unlink(self._marker)
            else:
                os.unlink(self._marker.name, dir_fd=directory_descriptor)
        except FileNotFoundError:
            return
        except OSError as error:
            raise LeaseUnsafe from error

    def _discard_created_marker(self, descriptor: int, directory_descriptor: int | None) -> bool:
        try:
            own = os.fstat(descriptor)
            entry = self._lstat_marker(directory_descriptor)
            if entry is None:
                return True
            if not is_owned_regular(entry) or (entry.st_dev, entry.st_ino) != (own.st_dev, own.st_ino):
                return False
            self._unlink_marker(directory_descriptor)
        except (OSError, LeaseError):
            return False
        return True

    def _marker_age(self, entry: os.stat_result) -> float:
        try:
            return self._now() - entry.st_mtime
        except OSError as error:
            raise LeaseUnsafe from error

    def _stamp_new_marker(self, descriptor: int, directory_descriptor: int | None) -> None:
        fchmod = getattr(os, "fchmod", None)
        if fchmod is not None:
            fchmod(descriptor, MARKER_MODE)
        self._set_timestamp(descriptor, directory_descriptor)

    def _touch_marker(self, descriptor: int, directory_descriptor: int | None) -> None:
        self._set_timestamp(descriptor, directory_descriptor)

    def _set_timestamp(self, descriptor: int, directory_descriptor: int | None) -> None:
        stamp = self._now()
        times = (stamp, stamp)
        if os.utime in os.supports_fd:
            os.utime(descriptor, times)
            return
        if directory_descriptor is None:
            os.utime(self._marker, times)
            return
        os.utime(self._marker.name, times, dir_fd=directory_descriptor)

    def _close_directory(self, directory_descriptor: int | None) -> None:
        if directory_descriptor is None:
            return
        close_descriptor(directory_descriptor)
