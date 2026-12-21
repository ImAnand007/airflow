from __future__ import annotations

import time
from collections.abc import Callable

_clock: Callable[[], float] = time.monotonic


def now() -> float:
    """The current time on the clock the target's window wait measures with."""
    return _clock()


def use_clock(clock: Callable[[], float]) -> None:
    """Set the clock the target's window wait measures with; a test passes a fake."""
    global _clock
    _clock = clock


def opened_window(reader, path: str) -> bool:
    """Make the app an action just opened the command's target; False when it is not running."""
    from . import target
    return target.move(reader, path) is not None
