from __future__ import annotations

import time
from collections.abc import Callable

DEFAULT_WAIT_IN_SECONDS = 8.0

_clock: Callable[[], float] = time.monotonic


def now() -> float:
    """The current time on the clock the pin wait measures with."""
    return _clock()


def use_clock(clock: Callable[[], float]) -> None:
    """Set the clock the pin wait measures with; a test passes a fake."""
    global _clock
    _clock = clock


def wait_in_seconds() -> float:
    """How long to wait for an opened app to show its window, from data/fast.yaml."""
    from .fast import config
    return float((config().get("background") or {}).get("pin_wait_s", DEFAULT_WAIT_IN_SECONDS))
