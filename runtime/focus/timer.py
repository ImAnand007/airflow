from __future__ import annotations

import threading
from collections.abc import Callable


class ThreadingScheduler:
    def schedule(self, delay_in_seconds: float, callback: Callable[[], None]) -> threading.Timer:
        """Start a daemon timer that calls the callback after the delay.

        Returns:
            The timer handle for `cancel`.
        """
        timer = threading.Timer(max(0.0, delay_in_seconds), callback)
        timer.daemon = True
        timer.start()
        return timer

    def cancel(self, handle: object) -> None:
        """Cancel a timer that is still waiting to fire."""
        if isinstance(handle, threading.Timer):
            handle.cancel()
