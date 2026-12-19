from __future__ import annotations

import subprocess
import threading
import time
from collections import deque
from collections.abc import Sequence

import pytest

from runtime.providers.input_writer import INPUT_THREAD_NAME
from runtime.providers.process import STOP_WAIT_IN_SECONDS, Subprocess


class EndedReader:
    def __init__(self, chunks: Sequence[bytes] = ()) -> None:
        self._chunks = deque(chunks)
        self._lock = threading.Lock()
        self.closed = False

    def read1(self, size: int) -> bytes:
        with self._lock:
            if self.closed or not self._chunks:
                return b""
            chunk = self._chunks.popleft()
            if len(chunk) > size:
                self._chunks.appendleft(chunk[size:])
                chunk = chunk[:size]
            return chunk

    def close(self) -> None:
        with self._lock:
            self.closed = True


class FailingReader:
    def __init__(self, message: str) -> None:
        self._message = message
        self.closed = False

    def read1(self, size: int) -> bytes:
        raise OSError(self._message)

    def close(self) -> None:
        self.closed = True


class RecordingStdin:
    def __init__(self, is_blocking: bool = False) -> None:
        self._is_blocking = is_blocking
        self._is_released = False
        self._condition = threading.Condition()
        self._written = bytearray()
        self.closed = False
        self.flushes = 0
        self.write_started = threading.Event()

    @property
    def written(self) -> bytes:
        with self._condition:
            return bytes(self._written)

    def write(self, data: bytes) -> int:
        with self._condition:
            self.write_started.set()
            while self._is_blocking and not self._is_released and not self.closed:
                self._condition.wait()
            if self.closed:
                raise BrokenPipeError("the pipe is closed")
            self._written.extend(data)
            return len(data)

    def flush(self) -> None:
        with self._condition:
            if self.closed:
                raise BrokenPipeError("the pipe is closed")
            self.flushes += 1

    def close(self) -> None:
        with self._condition:
            self.closed = True
            self._condition.notify_all()

    def release(self) -> None:
        with self._condition:
            self._is_released = True
            self._condition.notify_all()


class FakeSpawnedProcess:
    def __init__(self, stdin: RecordingStdin | None = None, stdout: EndedReader | None = None,
                 stderr: EndedReader | FailingReader | None = None,
                 returncode: int | None = 0) -> None:
        self.stdin = stdin
        self.stdout = stdout if stdout is not None else EndedReader()
        self.stderr = stderr if stderr is not None else EndedReader()
        self.returncode = returncode
        self.killed = False

    def poll(self) -> int | None:
        return self.returncode

    def kill(self) -> None:
        self.killed = True

    def wait(self, timeout: float | None = None) -> int:
        if self.returncode is None:
            raise subprocess.TimeoutExpired("fake-planner", timeout or 0)
        return self.returncode

    def exit(self, returncode: int) -> None:
        self.returncode = returncode


def make_process(spawned: FakeSpawnedProcess, timeout_in_seconds: float = 2.0) -> Subprocess:
    return Subprocess(["planner"], ".", {}, timeout_in_seconds, spawn=lambda argv, **options: spawned)


def input_writer_threads() -> list[threading.Thread]:
    return [thread for thread in threading.enumerate() if thread.name == INPUT_THREAD_NAME]


def test_result_after_successful_exit_closes_input_and_ends_the_writer_thread() -> None:
    stdin = RecordingStdin()
    spawned = FakeSpawnedProcess(stdin=stdin, stderr=EndedReader([b"warning"]))
    process = make_process(spawned)
    try:
        process.send("first message\n")

        result = process.result()

        assert result.returncode == 0
        assert result.stderr == "warning"
        assert stdin.closed is True
        assert input_writer_threads() == []
    finally:
        process.stop()


def test_send_after_a_finished_result_fails_without_writing() -> None:
    stdin = RecordingStdin()
    spawned = FakeSpawnedProcess(stdin=stdin)
    process = make_process(spawned)
    try:
        process.send("first message\n")
        process.result()

        with pytest.raises(OSError):
            process.send("late message\n")

        assert stdin.written == b"first message\n"
        assert input_writer_threads() == []
    finally:
        process.stop()


def test_lines_leaves_input_open_for_more_messages_until_the_program_exits() -> None:
    stdin = RecordingStdin()
    spawned = FakeSpawnedProcess(stdin=stdin, stdout=EndedReader([b"reply\n"]), returncode=None)
    process = make_process(spawned)
    try:
        process.send("first\n")

        assert list(process.lines()) == ["reply\n"]
        assert stdin.closed is False

        process.send("second\n")
        assert stdin.written == b"first\nsecond\n"

        spawned.exit(0)
        result = process.result()

        assert result.returncode == 0
        assert stdin.closed is True
        assert input_writer_threads() == []
    finally:
        spawned.exit(0)
        process.stop()


def test_result_closes_input_when_stderr_reading_fails_without_masking_the_error() -> None:
    stdin = RecordingStdin()
    spawned = FakeSpawnedProcess(stdin=stdin, stderr=FailingReader("stderr failed"))
    process = make_process(spawned)
    try:
        process.send("first message\n")

        with pytest.raises(OSError, match="stderr failed"):
            process.result()

        assert stdin.closed is True
        assert input_writer_threads() == []
    finally:
        process.stop()


def test_result_cancels_a_blocked_send_and_stays_within_its_bound() -> None:
    stdin = RecordingStdin(is_blocking=True)
    spawned = FakeSpawnedProcess(stdin=stdin)
    process = make_process(spawned)
    errors: list[Exception] = []

    def send() -> None:
        try:
            process.send("message " * 4000)
        except Exception as error:
            errors.append(error)

    sender = threading.Thread(target=send)
    sender.start()
    try:
        assert stdin.write_started.wait(timeout=1.0)

        started = time.monotonic()
        result = process.result()
        elapsed = time.monotonic() - started
        sender.join(timeout=0.5)

        assert result.returncode == 0
        assert elapsed < STOP_WAIT_IN_SECONDS + 0.5
        assert not sender.is_alive()
        assert len(errors) == 1
        assert isinstance(errors[0], OSError)
    finally:
        stdin.release()
        process.stop()
        sender.join(timeout=1.0)
