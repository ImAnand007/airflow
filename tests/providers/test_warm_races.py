from collections.abc import Callable

import pytest

from runtime.providers.warm import WarmPool
from tests.support.providers_fakes import FakeProcess, FakeTimer


@pytest.mark.parametrize("close", [False, True])
def test_late_expiry_cannot_stop_a_replacement_process(close: bool) -> None:
    timers = []

    def schedule(delay: float, callback: Callable[[], None]) -> FakeTimer:
        timer = FakeTimer(delay, callback)
        timers.append(timer)
        return timer

    original, replacement = FakeProcess(), FakeProcess()
    processes = iter([original, replacement])
    pool = WarmPool(lambda: next(processes), timer=schedule)
    pool.warm()
    if close:
        pool.close()
        assert original.stopped
    else:
        assert pool.take() is original

    pool.warm()
    timers[0].fire()
    assert not replacement.stopped
    assert pool.take() is replacement
    assert all(timer.cancelled for timer in timers)
