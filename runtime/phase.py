from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager


class LongPhase:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._depth = 0
        self._generation = 0

    def is_set(self) -> bool:
        """Whether a long phase is running now."""
        with self._lock:
            return self._depth > 0

    @contextmanager
    def held(self) -> Iterator[None]:
        """Mark the work inside as a long phase: a cloud plan, or a line repeated until told to stop.

        Leaving waits for a decode that `hearing` let start, so none is still running after it.
        """
        with self._lock:
            if self._depth == 0:
                self._generation += 1
            self._depth += 1

        try:
            yield
        finally:
            with self._lock:
                self._depth -= 1

    @contextmanager
    def hearing(self) -> Iterator[bool]:
        """Keep the phase as it is for the work inside, and say whether it is long.

        The local selector and the speech model both run on MLX, and they must never run at the
        same time on two threads. In a long phase the local models are idle (the work is network
        calls and key presses), so only there may the speech model listen for a stop while a
        command runs. The phase cannot end while the work inside runs: a decode started here is
        over before the command goes back to the local models.
        """
        with self.hearing_generation() as generation:
            yield generation is not None

    @contextmanager
    def hearing_generation(self) -> Iterator[int | None]:
        """Keep the phase stable and identify the current continuous long phase."""
        with self._lock:
            yield self._generation if self._depth > 0 else None
