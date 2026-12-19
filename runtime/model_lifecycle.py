from __future__ import annotations

import logging
import threading
from typing import Callable, Protocol

WARM_THREAD_NAME = "freefall-warm"


class ReleasableModel(Protocol):
    def ensure(self) -> object: ...

    def release(self) -> bool: ...


class ModelLifecycle:
    def __init__(self, models: Callable[[], list[ReleasableModel]]) -> None:
        self._models = models
        self._state_lock = threading.Lock()
        self._work_lock = threading.Lock()
        self._is_active = False
        self._is_closed = False
        self._generation = 0

    def set_active(self, is_active: bool) -> None:
        """Preserve queued work while the command stays active."""
        with self._state_lock:
            if self._is_closed or (is_active and self._is_active):
                return
            self._is_active = is_active
            self._generation += 1

    def close(self) -> None:
        """Stop all future lifecycle work permanently."""
        with self._state_lock:
            self._is_closed = True
            self._generation += 1

    def warm(self) -> None:
        """Start a background warm-up for active models only."""
        with self._state_lock:
            if self._is_closed or not self._is_active:
                return
            self._generation += 1
            generation = self._generation

        threading.Thread(target=self._run, args=(generation, True),
                         name=WARM_THREAD_NAME, daemon=True).start()

    def release(self) -> None:
        """Release idle models on the calling timer worker."""
        with self._state_lock:
            if self._is_closed or self._is_active:
                return
            generation = self._generation

        self._run(generation, False)

    def _run(self, generation: int, is_active: bool) -> None:
        with self._work_lock:
            if self._is_current(generation, is_active):
                self._apply(generation, is_active)

    def _apply(self, generation: int, is_active: bool) -> None:
        for model in self._models():
            if not self._is_current(generation, is_active):
                return
            operation = model.ensure if is_active else model.release
            try:
                operation()
            except Exception:  # noqa: BLE001  other models can still be ready
                logging.getLogger(__name__).debug("Model %s failed", "warm-up" if is_active else "release")

    def _is_current(self, generation: int, is_active: bool) -> bool:
        with self._state_lock:
            return not self._is_closed and self._is_active == is_active and self._generation == generation
