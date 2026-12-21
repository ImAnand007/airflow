from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path

from .reader import is_owned_regular, is_safe_directory

MARKER_NAME = "debug.active"
MARKER_MODE = 0o600
LEASE_TTL_SECONDS = 10.0
HEARTBEAT_INTERVAL_SECONDS = 3.0
_CREATE_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
_CREATE_FLAGS |= getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_BINARY", 0)


class LeaseError(Exception):
    """Base failure for the live session marker."""


class LeaseConflict(LeaseError):
    """Another live session already owns a fresh marker."""


class LeaseUnsafe(LeaseError):
    """The directory or marker is not in a state safe to use."""


class LeaseLost(LeaseError):
    """The live session marker was removed or replaced."""


class MarkerLease:
    """Exclusive owner-only heartbeat marker in the logs directory."""

    def __init__(self, logs_directory: Path, now: Callable[[], float] = time.time) -> None:
        self._logs_directory = logs_directory
        self._marker = logs_directory / MARKER_NAME
        self._now = now
        self._descriptor: int | None = None

    def acquire(self) -> None:
        """Create the marker exclusively, recovering a stale marker after its TTL."""
        if not is_safe_directory(self._logs_directory):
            raise LeaseUnsafe
        for _ in range(3):
            descriptor = self._create_exclusive()
            if descriptor is not None:
                self._descriptor = descriptor
                return
            if not self._clear_stale():
                raise LeaseConflict
        raise LeaseConflict

    def refresh(self) -> None:
        """Refresh the marker timestamp after confirming the path still names our file."""
        descriptor = self._descriptor
        if descriptor is None or not self._is_current(descriptor):
            raise LeaseLost
        try:
            self._stamp(descriptor)
        except OSError as error:
            raise LeaseLost from error
        if not self._is_current(descriptor):
            raise LeaseLost

    def release(self) -> None:
        """Remove our own marker if it is still present, then close its descriptor."""
        descriptor = self._descriptor
        self._descriptor = None
        if descriptor is None:
            return
        try:
            entry = os.lstat(self._marker)
            own = os.fstat(descriptor)
            if is_owned_regular(entry) and (entry.st_dev, entry.st_ino) == (own.st_dev, own.st_ino):
                os.unlink(self._marker)
        except OSError:
            pass
        finally:
            try:
                os.close(descriptor)
            except OSError:
                pass

    def _create_exclusive(self) -> int | None:
        try:
            descriptor = os.open(self._marker, _CREATE_FLAGS, MARKER_MODE)
        except FileExistsError:
            return None
        except OSError as error:
            raise LeaseUnsafe from error
        try:
            entry = os.fstat(descriptor)
            if not is_owned_regular(entry):
                raise LeaseUnsafe
            self._stamp(descriptor)
        except (OSError, LeaseError) as error:
            os.close(descriptor)
            if isinstance(error, LeaseUnsafe):
                raise
            raise LeaseUnsafe from error
        return descriptor

    def _is_current(self, descriptor: int) -> bool:
        try:
            entry = os.lstat(self._marker)
            own = os.fstat(descriptor)
        except OSError:
            return False
        return is_owned_regular(entry) and (entry.st_dev, entry.st_ino) == (own.st_dev, own.st_ino)

    def _clear_stale(self) -> bool:
        try:
            entry = os.lstat(self._marker)
        except FileNotFoundError:
            return True
        except OSError as error:
            raise LeaseUnsafe from error
        if not is_owned_regular(entry):
            raise LeaseUnsafe
        if self._now() - entry.st_mtime < LEASE_TTL_SECONDS:
            return False
        try:
            current = os.lstat(self._marker)
        except FileNotFoundError:
            return True
        if not is_owned_regular(current) or (current.st_dev, current.st_ino) != (entry.st_dev, entry.st_ino):
            return False
        if self._now() - current.st_mtime < LEASE_TTL_SECONDS:
            return False
        try:
            os.unlink(self._marker)
        except FileNotFoundError:
            return True
        except OSError as error:
            raise LeaseUnsafe from error
        return True

    def _stamp(self, descriptor: int) -> None:
        fchmod = getattr(os, "fchmod", None)
        if fchmod is not None:
            fchmod(descriptor, MARKER_MODE)
        stamp = self._now()
        times = (stamp, stamp)
        if os.utime in os.supports_fd:
            os.utime(descriptor, times)
            return
        os.utime(self._marker, times)
