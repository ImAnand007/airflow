from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from ..snapshot import Snapshot
from .observing import Observation


class ObservationLease:
    def __init__(self, observation: Observation | None) -> None:
        self._observation = observation
        self._lock = threading.RLock()
        self._owner_thread: int | None = None
        self._pending_clear = False
        self._closed = False
        self._cleared = False

    def bind(self, snapshot: Snapshot) -> bool | None:
        """Bind a snapshot to the observation unless it has been closed."""
        with self._lock:
            if self._closed or self._observation is None:
                return
            self._cleared = False
            observation = self._observation
        return observation.bind(snapshot)

    def has_changed(self) -> bool:
        """Whether the observation has changed, or False when there is none left."""
        with self._lock:
            observation = self._observation
            if observation is None:
                return False
            return observation.has_changed()

    def clear(self) -> None:
        """Clear the observation now, or defer it while the worker owns it."""
        with self._lock:
            observation = self._observation
            if observation is None or self._cleared:
                return
            if self._owner_thread is not None and self._owner_thread != threading.get_ident():
                self._pending_clear = True
                return
            self._cleared = True
            observation.clear()

    def close(self) -> None:
        """Clear the observation for the last time and refuse future binds."""
        with self._lock:
            self._closed = True
            owner = self._owner_thread
            if owner is not None and owner != threading.get_ident():
                self._pending_clear = True
                return
            observation, self._observation = self._observation, None
            if observation is None or self._cleared:
                return
            observation.clear()
            self._cleared = True

    def mark_uncleared(self) -> None:
        """Forget that the current watch was cleared, so a new capture can be cleared later."""
        with self._lock:
            self._cleared = False

    def begin_capture(self) -> bool:
        """Mark a new capture baseline, or refuse once the observation has been closed."""
        with self._lock:
            if self._closed:
                return False
            self._cleared = False
            return True

    @contextmanager
    def owned(self) -> Iterator[None]:
        """Give the current worker thread exclusive ownership of the observation."""
        with self._lock:
            self._owner_thread = threading.get_ident()
            pending = self._pending_clear
            self._pending_clear = False
            observation = self._observation
            try:
                if pending and observation is not None and not self._cleared:
                    self._cleared = True
                    observation.clear()
            except Exception:
                self._owner_thread = None
                raise
        try:
            yield
        finally:
            with self._lock:
                observation = self._observation
                should_clear = self._pending_clear or self._closed
                self._pending_clear = False
                self._owner_thread = None
                if self._closed:
                    self._observation = None
                if should_clear and observation is not None and not self._cleared:
                    self._cleared = True
                    observation.clear()
