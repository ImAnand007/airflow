from __future__ import annotations

import subprocess
import threading
import time

import pytest

from runtime.providers.process import (
    RESULT_WAIT_IN_SECONDS,
    STOP_WAIT_IN_SECONDS,
    Subprocess,
)


class IdleReader:
    def __init__(self) -> None:
        self._closed = threading.Event()

    def read1(self, size: int) -> bytes:
        self._closed.wait()
        return b""

    def close(self) -> None:
        self._closed.set()


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class ReapingProcess:
    def __init__(self, clock: FakeClock, exits_after_kill: bool = True) -> None:
        self.stdout = IdleReader()
        self.stderr = IdleReader()
        self.stdin = None
        self.returncode: int | None = None
        self.killed = 0
        self.wait_timeouts: list[float | None] = []
        self.kill_delay_in_seconds = 0.0
        self._clock = clock
        self._exits_after_kill = exits_after_kill
        self._lock = threading.Lock()

    def poll(self) -> int | None:
        with self._lock:
            return self.returncode

    def kill(self) -> None:
        if self.kill_delay_in_seconds > 0:
            time.sleep(self.kill_delay_in_seconds)

        with self._lock:
            self.killed += 1
            if self._exits_after_kill:
                self.returncode = -9

    def wait(self, timeout: float | None = None) -> int:
        with self._lock:
            self.wait_timeouts.append(timeout)
            if self.returncode is not None:
                return self.returncode

        if timeout is None:
            raise AssertionError("the result waited without a deadline")

        self._clock.advance(timeout)
        raise subprocess.TimeoutExpired("planner", timeout)


def make_process(process: ReapingProcess, clock: FakeClock) -> Subprocess:
    return Subprocess(
        ["planner"], ".", {}, 1.0, spawn=lambda argv, **options: process, clock=clock
    )


def test_stop_reaps_a_killed_program_with_a_bounded_wait() -> None:
    clock = FakeClock()
    process = ReapingProcess(clock)
    subprocess_process = make_process(process, clock)

    subprocess_process.stop()

    assert process.killed == 1
    assert process.wait_timeouts == [pytest.approx(STOP_WAIT_IN_SECONDS)]


def test_stop_returns_after_the_bound_when_the_program_does_not_exit() -> None:
    clock = FakeClock()
    process = ReapingProcess(clock, exits_after_kill=False)
    subprocess_process = make_process(process, clock)

    subprocess_process.stop()

    assert process.killed == 1
    assert len(process.wait_timeouts) == 1
    assert process.wait_timeouts[0] == pytest.approx(STOP_WAIT_IN_SECONDS)
    assert clock.now == pytest.approx(STOP_WAIT_IN_SECONDS)


def test_repeated_stops_kill_and_reap_only_once() -> None:
    clock = FakeClock()
    process = ReapingProcess(clock)
    subprocess_process = make_process(process, clock)

    subprocess_process.stop()
    subprocess_process.stop()

    assert process.killed == 1
    assert len(process.wait_timeouts) == 1


def test_concurrent_stops_kill_and_reap_only_once() -> None:
    clock = FakeClock()
    process = ReapingProcess(clock)
    process.kill_delay_in_seconds = 0.03
    subprocess_process = make_process(process, clock)
    barrier = threading.Barrier(2)
    errors: list[Exception] = []

    def stop() -> None:
        try:
            barrier.wait(timeout=1.0)
            subprocess_process.stop()
        except Exception as error:
            errors.append(error)

    threads = [threading.Thread(target=stop) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=1.0)

    assert errors == []
    assert all(not thread.is_alive() for thread in threads)
    assert process.killed == 1
    assert len(process.wait_timeouts) == 1


def test_result_kills_and_reaps_a_program_that_misses_its_deadline() -> None:
    clock = FakeClock()
    process = ReapingProcess(clock)
    subprocess_process = make_process(process, clock)

    result = subprocess_process.result()

    assert result.returncode == -9
    assert process.wait_timeouts[0] == pytest.approx(RESULT_WAIT_IN_SECONDS)
    assert process.wait_timeouts[1] <= STOP_WAIT_IN_SECONDS
    assert clock.now == pytest.approx(RESULT_WAIT_IN_SECONDS)


def test_result_times_out_within_its_total_deadline_when_kill_is_not_reaped() -> None:
    clock = FakeClock()
    process = ReapingProcess(clock, exits_after_kill=False)
    subprocess_process = make_process(process, clock)

    with pytest.raises(TimeoutError):
        subprocess_process.result()

    assert clock.now == pytest.approx(RESULT_WAIT_IN_SECONDS + STOP_WAIT_IN_SECONDS)
    assert all(timeout is not None for timeout in process.wait_timeouts)
    assert process.wait_timeouts[-1] <= STOP_WAIT_IN_SECONDS
