from __future__ import annotations

import threading
import time

import pytest

from runtime.frames.schema import Thumbnail
from runtime.perception import View
from runtime.perception.watch import (
    CONTENTION_TIMEOUT_IN_SECONDS,
    INTERVAL_IN_SECONDS,
    Watch,
    _next_deadline,
    Pacing,
    _wait_until,
)

WIDTH = HEIGHT = 8
FRAME = (0.0, 0.0, float(WIDTH), float(HEIGHT))
TARGET = (0.0, 0.0, 4.0, 4.0)
BASELINE = 10
CHANGED = 240


def make_view(number: int = 5, has_changed: bool = False) -> View:
    pixels = bytearray([BASELINE]) * (WIDTH * HEIGHT)
    if has_changed:
        pixels[WIDTH + 1] = CHANGED

    return View(number, FRAME, Thumbnail(bytes(pixels), (WIDTH, HEIGHT), 1.0, "signature", 0.0))


class ManualPacing:
    def __init__(
        self,
        interval_in_seconds: float = INTERVAL_IN_SECONDS,
        contention_timeout_in_seconds: float = CONTENTION_TIMEOUT_IN_SECONDS,
    ) -> None:
        self.interval_in_seconds = interval_in_seconds
        self.contention_timeout_in_seconds = contention_timeout_in_seconds
        self.now = 0.0
        self.timeouts: list[float] = []

    def clock(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds

    def wait(self, wake: threading.Event, timeout_in_seconds: float) -> bool:
        self.timeouts.append(timeout_in_seconds)
        self.now += timeout_in_seconds

        return wake.is_set()

    def pacing(self) -> Pacing:
        return Pacing(self.interval_in_seconds, self.contention_timeout_in_seconds, self.clock, self.wait)


class BlockedCapture:
    def __init__(self, view: View | None = None) -> None:
        self.view = view
        self.entered = threading.Event()
        self.release = threading.Event()
        self.calls = 0

    def __call__(self) -> View | None:
        self.calls += 1
        self.entered.set()
        self.release.wait(timeout=2.0)

        return self.view


def join_watch(watch: Watch) -> None:
    thread = watch._thread
    if thread is not None:
        thread.join(timeout=2.0)
        assert not thread.is_alive()


def close_without_blocking(watch: Watch) -> None:
    closer = threading.Thread(target=watch.close, daemon=True)
    closer.start()
    closer.join(timeout=1.0)
    assert not closer.is_alive()


def failing_capture() -> View:
    raise OSError("capture gone")


def test_schedule_skips_missed_slots_and_waits_on_events() -> None:
    assert _next_deadline(0.2, 0.2, 0.7) == pytest.approx(0.8)
    assert _next_deadline(0.2, 0.2, 0.2) == pytest.approx(0.4)
    pacing = ManualPacing()
    pacing.advance(1.0)

    assert _wait_until(0.5, pacing.pacing(), threading.Event()) is False
    assert pacing.timeouts == []

    wake = threading.Event()
    wake.set()
    assert Pacing().wait(wake, 60.0) is True
    assert Pacing().wait(threading.Event(), 0.0) is False


def test_background_watch_captures_on_constant_intervals() -> None:
    pacing = ManualPacing()
    stopped = threading.Event()
    captured_at: list[float] = []

    def capture() -> View:
        captured_at.append(pacing.clock())
        if len(captured_at) == 3:
            stopped.set()

        return make_view()

    watch = Watch(make_view(), capture, stopped.is_set, pacing.pacing())
    watch.start()
    join_watch(watch)

    assert captured_at == pytest.approx([0.2, 0.4, 0.6])
    assert pacing.timeouts == pytest.approx([0.2, 0.2, 0.2])


def test_slow_capture_skips_missed_intervals_without_backlog() -> None:
    pacing = ManualPacing()
    stopped = threading.Event()
    captured_at: list[float] = []

    def capture() -> View:
        captured_at.append(pacing.clock())
        if len(captured_at) == 1:
            pacing.advance(0.5)
        if len(captured_at) == 2:
            stopped.set()

        return make_view()

    watch = Watch(make_view(), capture, stopped.is_set, pacing.pacing())
    watch.start()
    join_watch(watch)

    assert captured_at == pytest.approx([0.2, 0.8])
    assert pacing.timeouts == pytest.approx([0.2, 0.1])


def test_close_wakes_waiter_and_does_not_wait_for_the_interval() -> None:
    entered = threading.Event()

    def waiter(wake: threading.Event, timeout_in_seconds: float) -> bool:
        entered.set()
        return wake.wait(timeout_in_seconds)

    pacing = Pacing(60.0, CONTENTION_TIMEOUT_IN_SECONDS, time.monotonic, waiter)
    watch = Watch(make_view(), make_view, lambda: False, pacing)
    watch.start()
    assert entered.wait(timeout=1.0)

    watch.close()
    join_watch(watch)

    assert watch.is_lost()


def test_stop_during_capture_rejects_stale_result_and_exits() -> None:
    pacing = ManualPacing()
    stopped = threading.Event()
    capture = BlockedCapture(make_view(has_changed=True))
    watch = Watch(make_view(), capture, stopped.is_set, pacing.pacing())
    watch.start()
    assert capture.entered.wait(timeout=1.0)

    stopped.set()
    capture.release.set()
    join_watch(watch)

    assert watch.is_lost()
    assert not watch.is_current(())


@pytest.mark.parametrize("kind", ["missing", "raises", "lost"])
def test_rejected_capture_loses_watch_and_exits(kind: str) -> None:
    pacing = ManualPacing()
    calls: list[int] = []

    def capture() -> View | None:
        calls.append(1)
        if kind == "raises":
            raise RuntimeError("capture failed")
        if kind == "lost":
            return make_view(number=6)

        return None

    watch = Watch(make_view(), capture, lambda: False, pacing.pacing())
    watch.start()
    join_watch(watch)

    assert calls == [1]
    assert watch.is_lost()
    assert not watch.is_current(())


def test_state_reads_and_stopped_start_never_capture() -> None:
    calls: list[int] = []

    def capture() -> View:
        calls.append(1)
        return make_view()

    watch = Watch(make_view(), capture, lambda: True)
    assert not watch.has_changed() and not watch.is_lost()
    watch.start()
    assert watch._thread is None and watch.is_lost()
    assert not watch.is_current(()) and calls == []
    watch.close()
    assert watch.has_changed() and watch.is_lost()


def test_is_current_performs_a_synchronous_final_capture() -> None:
    views = [make_view(), make_view(has_changed=True), make_view(has_changed=True)]
    watch = Watch(make_view(), lambda: views.pop(0), lambda: False)

    assert watch.is_current((TARGET,))
    assert not watch.is_current((TARGET,))
    assert watch.has_changed()
    assert not watch.is_lost()
    assert watch.is_current(())


def test_final_capture_failure_fails_closed() -> None:
    watch = Watch(make_view(), failing_capture, lambda: False)

    assert not watch.is_current((TARGET,))
    assert watch.is_lost()


def test_in_flight_worker_capture_times_out_final_capture_fail_closed() -> None:
    pacing = ManualPacing(contention_timeout_in_seconds=0.02)
    stopped = threading.Event()
    capture = BlockedCapture(make_view())
    watch = Watch(make_view(), capture, stopped.is_set, pacing.pacing())
    watch.start()
    assert capture.entered.wait(timeout=1.0)

    try:
        assert not watch.is_current((TARGET,))
        assert not watch.is_lost()
        assert capture.calls == 1
    finally:
        stopped.set()
        capture.release.set()
        join_watch(watch)


def test_concurrent_close_returns_during_capture_and_rejects_stale_result() -> None:
    pacing = ManualPacing()
    capture = BlockedCapture(make_view(has_changed=True))
    watch = Watch(make_view(), capture, lambda: False, pacing.pacing())
    watch.start()
    assert capture.entered.wait(timeout=1.0)

    try:
        close_without_blocking(watch)
        assert watch.is_lost()
        assert watch.has_changed()
        assert not watch.is_current(())
    finally:
        capture.release.set()

    join_watch(watch)
    assert capture.calls == 1


def test_close_during_final_capture_rejects_result_without_blocking() -> None:
    capture = BlockedCapture(make_view())
    watch = Watch(make_view(), capture, lambda: False)
    outcomes: list[bool] = []
    current = threading.Thread(target=lambda: outcomes.append(watch.is_current(())), daemon=True)
    current.start()
    assert capture.entered.wait(timeout=1.0)

    try:
        close_without_blocking(watch)
        assert watch.is_lost()
    finally:
        capture.release.set()
        current.join(timeout=1.0)

    assert outcomes == [False]
    assert capture.calls == 1
