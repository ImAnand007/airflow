from __future__ import annotations

import itertools
import time

import pytest


@pytest.fixture
def background_off(monkeypatch):
    """A case about the command flow, not about working in a window that is not in front."""
    from runtime import target as command_target
    monkeypatch.setattr(command_target, "is_enabled", lambda: False)


@pytest.fixture(autouse=True)
def instant_pin_wait():
    """The real wait for an opened app is `background.pin_wait_s` (8 seconds); a clock that has
    already passed it keeps a test off the wall clock."""
    from runtime import pinning
    ticks = itertools.count()
    pinning.use_clock(lambda: float(next(ticks)) * 100.0)
    yield
    pinning.use_clock(time.monotonic)
