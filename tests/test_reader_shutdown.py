from __future__ import annotations

import io
import threading
import time

from runtime.providers.linepipe import (
    JOIN_TIMEOUT_IN_SECONDS,
    STDERR_THREAD_NAME,
    STDOUT_THREAD_NAME,
    LinePipe,
)


class RetainedChildPipe(io.RawIOBase):
    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._is_finished = False
        self.waiting = threading.Event()
        self.close_event = threading.Event()
        self.close_calls = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: bytearray) -> int:
        with self._condition:
            self.waiting.set()
            while not self._is_finished:
                self._condition.wait()
        return 0

    def release(self) -> None:
        with self._condition:
            self._is_finished = True
            self._condition.notify_all()

    def close(self) -> None:
        with self._condition:
            self.close_calls += 1
        super().close()
        self.close_event.set()


class UnblockingReader:
    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._is_closed = False
        self.close_calls = 0

    def read1(self, size: int) -> bytes:
        with self._condition:
            while not self._is_closed:
                self._condition.wait()
        return b""

    def close(self) -> None:
        with self._condition:
            self.close_calls += 1
            self._is_closed = True
            self._condition.notify_all()


class InterruptibleReader:
    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._is_interrupted = False
        self.waiting = threading.Event()
        self.close_event = threading.Event()
        self.interrupt_calls = 0
        self.close_calls = 0

    def read1(self, size: int) -> bytes:
        with self._condition:
            self.waiting.set()
            while not self._is_interrupted:
                self._condition.wait()
        return b""

    def interrupt(self) -> None:
        with self._condition:
            self.interrupt_calls += 1
            self._is_interrupted = True
            self._condition.notify_all()

    def close(self) -> None:
        with self._condition:
            self.close_calls += 1
        self.close_event.set()


def live_reader_threads() -> list[threading.Thread]:
    names = {STDOUT_THREAD_NAME, STDERR_THREAD_NAME}
    return [thread for thread in threading.enumerate() if thread.name in names]


def test_close_returns_within_the_bound_when_a_buffered_reader_waits_on_a_retained_pipe() -> None:
    raw = RetainedChildPipe()
    reader = io.BufferedReader(raw)
    stderr = UnblockingReader()
    pipe = LinePipe(reader, stderr)
    closer = threading.Thread(target=pipe.close, daemon=True)
    try:
        assert raw.waiting.wait(timeout=1.0)

        started = time.monotonic()
        closer.start()
        closer.join(timeout=JOIN_TIMEOUT_IN_SECONDS + 1.0)

        assert closer.is_alive() is False
        assert time.monotonic() - started < JOIN_TIMEOUT_IN_SECONDS + 1.0
        assert raw.close_calls == 0

        raw.release()
        assert raw.close_event.wait(timeout=1.0)
        assert raw.close_calls == 1
    finally:
        raw.release()
        pipe.close()
        raw.close_event.wait(timeout=1.0)


def test_close_interrupts_an_interruptible_reader_and_its_thread_closes_the_reader() -> None:
    stdout = InterruptibleReader()
    stderr = UnblockingReader()
    pipe = LinePipe(stdout, stderr)
    try:
        assert stdout.waiting.wait(timeout=1.0)

        pipe.close()

        assert stdout.interrupt_calls == 1
        assert stdout.close_calls == 1
        assert stdout.close_event.is_set()
        assert stderr.close_calls == 1
        assert live_reader_threads() == []
    finally:
        pipe.close()
