from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass

from .snapshot import Snapshot

Prime = Callable[[Snapshot], object]
PrimeRunner = Callable[[Prime, Snapshot, int, int], None]


@dataclass(frozen=True)
class _PrimeTask:
    prime: Prime
    snapshot: Snapshot
    generation: int
    clear_epoch: int


class VoicePreparation:
    def __init__(self, run: PrimeRunner) -> None:
        """Run selector priming on one daemon worker, keeping only the latest pending screen.

        Args:
            run: Called with the prime callable, snapshot, command generation and clear epoch.
        """
        self._run = run
        self._condition = threading.Condition()
        self._pending: _PrimeTask | None = None
        self._clear_epoch = 0
        self._closed = False
        self._worker: threading.Thread | None = None

    def schedule(self, prime: Prime, snapshot: Snapshot, generation: int) -> None:
        """Replace the pending screen with this latest one and wake the worker."""
        with self._condition:
            if self._closed:
                return
            self._pending = _PrimeTask(prime, snapshot, generation, self._clear_epoch)
            if self._worker is None:
                self._worker = threading.Thread(target=self._work, name="freefall-prime", daemon=True)
                self._worker.start()
            self._condition.notify()

    def is_current(self, clear_epoch: int) -> bool:
        """Whether the worker is open and no clear happened since the task was queued."""
        with self._condition:
            return not self._closed and clear_epoch == self._clear_epoch

    def invalidate(self) -> None:
        """Drop pending priming and make every task already taken stale."""
        with self._condition:
            self._clear_epoch += 1
            self._pending = None

    def close(self) -> None:
        """Refuse new work and let the worker reach its final guard check and exit."""
        with self._condition:
            self._closed = True
            self._condition.notify_all()

    def _work(self) -> None:
        while True:
            if not self._run_next_task():
                return

    def _run_next_task(self) -> bool:
        task = self._next_task()
        if task is None:
            return False
        self._run(task.prime, task.snapshot, task.generation, task.clear_epoch)
        return True

    def _next_task(self) -> _PrimeTask | None:
        with self._condition:
            while self._pending is None and not self._closed:
                self._condition.wait()
            task = self._pending
            self._pending = None
            return task
