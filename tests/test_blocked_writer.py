from __future__ import annotations

import subprocess
import threading
import time
import pytest

from runtime.providers.input_writer import INPUT_THREAD_NAME
from runtime.providers.process import Subprocess

PIPE_CAPACITY_BYTES = 1024
RESULT_TIMEOUT_IN_SECONDS = 0.15
STOP_TIMEOUT_IN_SECONDS = 5.0


class IdleReader:
    def __init__(self) -> None:
        self._closed = threading.Event()

    def read1(self, size: int) -> bytes:
        self._closed.wait()
        return b""

    def close(self) -> None:
        self._closed.set()


class BlockedStdin:
    def __init__(self, capacity: int = PIPE_CAPACITY_BYTES) -> None:
        self._capacity = capacity
        self._condition = threading.Condition()
        self._data = bytearray()
        self._written = bytearray()
        self.closed = False
        self._is_broken = False
        self._active_writes = 0
        self.write_started = threading.Event()
        self.close_while_writing = False
        self.writer_thread_id: int | None = None
        self.close_thread_id: int | None = None
        self.flushes = 0

    @property
    def written(self) -> bytes:
        with self._condition:
            return bytes(self._written)

    def write(self, data: bytes) -> int:
        with self._condition:
            self._active_writes += 1
            self.writer_thread_id = threading.get_ident()
            try:
                while True:
                    if self._is_broken or self.closed:
                        raise BrokenPipeError("the pipe is closed")

                    available_bytes = self._capacity - len(self._data)
                    if available_bytes > 0:
                        accepted = data[:available_bytes]
                        self._data.extend(accepted)
                        self._written.extend(accepted)
                        return len(accepted)

                    self.write_started.set()
                    self._condition.wait()
            finally:
                self._active_writes -= 1

    def flush(self) -> None:
        with self._condition:
            if self._is_broken or self.closed:
                raise BrokenPipeError("the pipe is closed")

            self.flushes += 1

    def close(self) -> None:
        with self._condition:
            if self._active_writes > 0:
                self.close_while_writing = True

            self.close_thread_id = threading.get_ident()
            self.closed = True
            self._condition.notify_all()

    def drain(self, amount: int) -> None:
        with self._condition:
            del self._data[:amount]
            self._condition.notify_all()

    def break_pipe(self) -> None:
        with self._condition:
            self._is_broken = True
            self._condition.notify_all()


class BlockedProcess:
    def __init__(self, stdin: BlockedStdin) -> None:
        self.stdin = stdin
        self.stdout = IdleReader()
        self.stderr = IdleReader()
        self.returncode: int | None = None
        self.killed = False

    def poll(self) -> int | None:
        return self.returncode

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9
        self.stdin.break_pipe()

    def wait(self, timeout: float | None = None) -> int:
        if self.returncode is None:
            raise subprocess.TimeoutExpired("fake-planner", timeout or 0)

        return self.returncode


def make_process(stdin: BlockedStdin, timeout_in_seconds: float = STOP_TIMEOUT_IN_SECONDS
                 ) -> tuple[Subprocess, BlockedProcess]:
    spawned = BlockedProcess(stdin)
    process = Subprocess(
        ["planner", "--input-format", "stream-json"], ".", {}, timeout_in_seconds,
        spawn=lambda argv, **options: spawned,
    )

    return process, spawned


def start_send(process: Subprocess, text: str, barrier: threading.Barrier | None = None
               ) -> tuple[threading.Thread, list[Exception]]:
    errors: list[Exception] = []

    def send() -> None:
        if barrier is not None:
            barrier.wait(timeout=1.0)

        try:
            process.send(text)
        except Exception as error:
            errors.append(error)

    thread = threading.Thread(target=send)
    thread.start()

    return thread, errors


def wait_for_writer_threads_to_end() -> None:
    assert not any(thread.name == INPUT_THREAD_NAME for thread in threading.enumerate())


def test_send_to_a_child_that_never_reads_times_out_at_its_deadline() -> None:
    stdin = BlockedStdin()
    process, spawned = make_process(stdin, timeout_in_seconds=RESULT_TIMEOUT_IN_SECONDS)
    started = time.monotonic()
    thread, errors = start_send(process, "x" * 32_768)
    try:
        thread.join(timeout=1.0)
        elapsed = time.monotonic() - started
        if thread.is_alive():
            process.stop()
            thread.join(timeout=1.0)

        assert not thread.is_alive()
        assert len(errors) == 1
        assert isinstance(errors[0], TimeoutError)
        assert "did not answer in time" in str(errors[0])
        assert 0.1 <= elapsed < 1.0
        assert spawned.killed is True
        assert stdin.closed is True
        assert stdin.close_while_writing is False
        assert stdin.close_thread_id == stdin.writer_thread_id
        wait_for_writer_threads_to_end()
    finally:
        process.stop()
        thread.join(timeout=1.0)


def test_stop_cancels_a_blocked_send_and_lets_the_writer_thread_close_input() -> None:
    stdin = BlockedStdin()
    process, spawned = make_process(stdin)
    thread, errors = start_send(process, "x" * 32_768)
    try:
        assert stdin.write_started.wait(timeout=1.0)
        started = time.monotonic()
        process.stop()
        elapsed = time.monotonic() - started
        thread.join(timeout=1.0)

        assert elapsed < 0.5
        assert not thread.is_alive()
        assert len(errors) == 1
        assert isinstance(errors[0], OSError)
        assert spawned.killed is True
        assert stdin.closed is True
        assert stdin.close_while_writing is False
        assert stdin.close_thread_id == stdin.writer_thread_id
        wait_for_writer_threads_to_end()
    finally:
        process.stop()
        thread.join(timeout=1.0)


def test_stop_cancels_queued_concurrent_sends_without_hanging() -> None:
    stdin = BlockedStdin()
    process, spawned = make_process(stdin)
    barrier = threading.Barrier(3)
    senders = [start_send(process, f"message {index}\n" * 1000, barrier=barrier) for index in range(3)]
    try:
        assert stdin.write_started.wait(timeout=1.0)
        started = time.monotonic()
        process.stop()
        elapsed = time.monotonic() - started
        for thread, _ in senders:
            thread.join(timeout=1.0)

        assert elapsed < 0.5
        assert all(not thread.is_alive() for thread, _ in senders)
        assert all(len(errors) == 1 and isinstance(errors[0], OSError) for _, errors in senders)
        assert spawned.killed is True
        assert stdin.closed is True
        assert stdin.close_while_writing is False
        assert stdin.close_thread_id == stdin.writer_thread_id
        wait_for_writer_threads_to_end()
    finally:
        process.stop()
        for thread, _ in senders:
            thread.join(timeout=1.0)


def test_large_input_is_written_in_chunks_when_the_child_drains_the_pipe() -> None:
    stdin = BlockedStdin()
    process, _ = make_process(stdin, timeout_in_seconds=2.0)
    payload = "a" * 100_000
    draining = threading.Event()

    def drain_pipe() -> None:
        while not draining.is_set():
            stdin.drain(8192)
            time.sleep(0.001)

    drainer = threading.Thread(target=drain_pipe, daemon=True)
    drainer.start()
    try:
        process.send(payload)

        assert stdin.written == payload.encode("utf-8")
        assert stdin.flushes == 1
        assert stdin.closed is False
    finally:
        draining.set()
        drainer.join(timeout=1.0)
        process.stop()


def test_repeated_sends_are_flushed_in_order_without_closing_the_input() -> None:
    stdin = BlockedStdin()
    process, spawned = make_process(stdin)
    try:
        process.send("first\n")
        process.send("second\n")
        process.send("third\n")

        assert stdin.written == b"first\nsecond\nthird\n"
        assert stdin.flushes == 3
        assert stdin.closed is False
    finally:
        process.stop()

    assert spawned.killed is True
    assert stdin.closed is True
    wait_for_writer_threads_to_end()


def test_send_after_stop_fails_without_blocking() -> None:
    stdin = BlockedStdin()
    process, spawned = make_process(stdin)
    process.stop()
    started = time.monotonic()

    with pytest.raises(OSError):
        process.send("late\n")

    assert time.monotonic() - started < 0.5
    assert stdin.written == b""
    assert stdin.flushes == 0
    assert spawned.killed is True
