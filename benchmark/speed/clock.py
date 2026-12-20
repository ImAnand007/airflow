from __future__ import annotations

import time


class SimulatedClock:
    def __init__(self) -> None:
        self._offset_in_seconds = 0.0

    def now(self) -> float:
        """The real clock plus every simulated wait recorded so far."""
        return time.monotonic() + self._offset_in_seconds

    def sleep(self, seconds: float) -> None:
        """Record a simulated wait without blocking."""
        if seconds > 0:
            self._offset_in_seconds += seconds
