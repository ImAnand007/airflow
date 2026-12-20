from __future__ import annotations

import threading
import time
from typing import Callable

from .process import Process


class WarmPool:
    def __init__(self, start: Callable[[], Process], clock: Callable[[], float] = time.monotonic,
                 ttl_in_seconds: float = 20.0, timer: Callable[..., object] = threading.Timer):
        self._start = start
        self._clock = clock
        self._ttl_in_seconds = ttl_in_seconds
        self._timer_factory = timer
        self._waiting: Process | None = None
        self._started_at = 0.0
        self._timer = None
        self._lock = threading.Lock()
        self._generation = 0

    def warm(self) -> None:
        """Start one waiting program unless one is already waiting."""
        with self._lock:
            if self._waiting is not None:
                return
            self._waiting = self._start()
            self._started_at = self._clock()
            self._generation += 1
            generation = self._generation
            self._timer = self._timer_factory(self._ttl_in_seconds, lambda: self._expire(generation))
            self._timer.daemon = True
            self._timer.start()

    def take(self) -> Process | None:
        """Take the waiting program, or None when there is none or it is stale."""
        process, started_at = self._detach()
        if process is None:
            return None
        if self._clock() - started_at > self._ttl_in_seconds:
            process.stop()
            return None

        return process

    def close(self) -> None:
        """Kill the waiting program, if any."""
        process, _ = self._detach()
        if process is not None:
            process.stop()

    def _detach(self) -> tuple[Process | None, float]:
        with self._lock:
            process, self._waiting = self._waiting, None
            timer, self._timer = self._timer, None
            started_at = self._started_at
        if timer is not None:
            timer.cancel()

        return process, started_at

    def _expire(self, generation: int) -> None:
        with self._lock:
            if self._generation != generation:
                return
            process, self._waiting = self._waiting, None
            self._timer = None
        if process is not None:
            process.stop()
