from __future__ import annotations

import logging
import threading
from collections import deque
from collections.abc import Callable

MAXIMUM_PENDING_JOBS = 4
WORKER_JOIN_TIMEOUT_IN_SECONDS = 0.1

_log = logging.getLogger(__name__)


class Worker:
    def __init__(self, capacity: int = MAXIMUM_PENDING_JOBS,
                 name: str = "freefall-realtime") -> None:
        self._capacity = capacity
        self._condition = threading.Condition()
        self._pending: deque[tuple[int, Callable[[int], None], bool]] = deque()
        self._generation = 0
        self._running: tuple[int, bool] | None = None
        self._closed = False
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)
        self._thread.start()

    def generation(self) -> int:
        """The current cancellation generation."""
        with self._condition:
            return self._generation

    def is_current(self, generation: int) -> bool:
        """Whether no cancellation or close happened since the generation was taken."""
        with self._condition:
            return not self._closed and generation == self._generation

    def submit(self, work: Callable[[int], None], *, is_mutation: bool = False,
               expected_generation: int | None = None) -> bool:
        """Enqueue one job under the current generation, or reject it when closed or full."""
        with self._condition:
            if self._closed:
                return False
            if expected_generation is not None and expected_generation != self._generation:
                return False
            if len(self._pending) >= self._capacity:
                return False

            self._pending.append((self._generation, work, is_mutation))
            self._condition.notify()

            return True

    def cancel(self) -> int:
        """Invalidate running and queued jobs, clear the queue and advance the generation."""
        with self._condition:
            self._generation += 1
            self._pending.clear()

            return self._generation

    def is_busy(self) -> bool:
        """Whether a job is running or queued."""
        with self._condition:
            return self._running is not None or bool(self._pending)

    def has_mutation(self) -> bool:
        """Whether a mutating job is running or queued."""
        with self._condition:
            if self._running is not None and self._running[1]:
                return True

            return any(is_mutation for _, _, is_mutation in self._pending)

    def wait_idle(self, timeout_in_seconds: float) -> bool:
        """Wait until no job is running or queued; True when the worker is idle."""
        with self._condition:
            return self._condition.wait_for(
                lambda: self._running is None and not self._pending, timeout_in_seconds)

    def close(self, timeout_in_seconds: float = WORKER_JOIN_TIMEOUT_IN_SECONDS) -> None:
        """Reject new jobs, discard queued ones and join the worker within the timeout."""
        with self._condition:
            self._closed = True
            self._generation += 1
            self._pending.clear()
            self._condition.notify_all()

        if self._thread is not threading.current_thread():
            self._thread.join(timeout_in_seconds)

    def is_alive(self) -> bool:
        """Whether the worker thread is still running."""
        return self._thread.is_alive()

    def _run(self) -> None:
        while True:
            job = self._next_job()
            if job is None:
                return

            generation, work, _ = job
            try:
                work(generation)
            except Exception:  # noqa: BLE001  a failed job must not stop later jobs
                _log.exception("realtime worker job failed")
            finally:
                with self._condition:
                    self._running = None
                    self._condition.notify_all()

    def _next_job(self) -> tuple[int, Callable[[int], None], bool] | None:
        with self._condition:
            while True:
                if self._closed:
                    return None
                while not self._pending:
                    self._condition.wait()
                    if self._closed:
                        return None

                generation, work, is_mutation = self._pending.popleft()
                if generation != self._generation:
                    continue

                self._running = (generation, is_mutation)
                return generation, work, is_mutation
