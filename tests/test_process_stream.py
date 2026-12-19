from __future__ import annotations

import subprocess
import threading
import time
from collections import deque
from typing import Sequence

import pytest

from runtime.providers.linepipe import (
    MAX_LINE_BYTES,
    MAX_STDERR_BYTES,
    STDERR_THREAD_NAME,
    STDOUT_THREAD_NAME,
    InvalidOutput,
    OutputLineTooLong,
)
from runtime.providers.process import Subprocess


class FakeReader:
    def __init__(self, chunks: Sequence[bytes] = ()):
        self._chunks: deque[bytes] = deque(chunks)
        self._condition = threading.Condition()
        self._finished = False
        self.closed = False
        self.waiting = threading.Event()
        self.total_read = 0

    def feed(self, chunk: bytes) -> None:
        with self._condition:
            self._chunks.append(chunk)
            self._condition.notify_all()

    def finish(self) -> None:
        with self._condition:
            self._finished = True
            self._condition.notify_all()

    def read1(self, size: int) -> bytes:
        with self._condition:
            self.waiting.set()
            while not self._chunks and not self._finished and not self.closed:
                self._condition.wait()
            self.waiting.clear()
            if self.closed or not self._chunks:
                return b""
            chunk = self._chunks.popleft()
            if len(chunk) > size:
                self._chunks.appendleft(chunk[size:])
                chunk = chunk[:size]
            self.total_read += len(chunk)
            return chunk

    def close(self) -> None:
        with self._condition:
            self.closed = True
            self._condition.notify_all()


class FakeStdin:
    def __init__(self) -> None:
        self.data = bytearray()
        self.flushes = 0
        self.closed = False

    def write(self, data: bytes) -> int:
        self.data.extend(data)
        return len(data)

    def flush(self) -> None:
        self.flushes += 1

    def close(self) -> None:
        self.closed = True


class FakePopen:
    def __init__(self, stdout: FakeReader | None = None, stderr: FakeReader | None = None,
                 returncode: int | None = 0):
        self.stdout = stdout if stdout is not None else FakeReader()
        self.stderr = stderr if stderr is not None else FakeReader()
        self.stdin = FakeStdin()
        self.returncode = returncode
        self.killed = False

    def poll(self) -> int | None:
        return self.returncode

    def kill(self) -> None:
        self.killed = True
        if self.returncode is None:
            self.returncode = -9

    def wait(self, timeout: float | None = None) -> int:
        if self.returncode is None:
            raise subprocess.TimeoutExpired("fake-planner", timeout or 0)
        return self.returncode


class FakeSpawn:
    def __init__(self, process: FakePopen) -> None:
        self.process = process

    def __call__(self, argv: Sequence[str], **options: object) -> FakePopen:
        return self.process


def make_process(popen: FakePopen, timeout_in_seconds: float = 1.0) -> Subprocess:
    return Subprocess(["planner", "--json"], ".", {}, timeout_in_seconds, spawn=FakeSpawn(popen))


def live_planner_readers() -> list[threading.Thread]:
    names = {STDOUT_THREAD_NAME, STDERR_THREAD_NAME}
    return [thread for thread in threading.enumerate() if thread.name in names]


def test_several_records_in_one_chunk_are_yielded_before_the_next_output() -> None:
    stdout = FakeReader([b"first\nsecond\nthird\n"])
    popen = FakePopen(stdout=stdout, returncode=None)
    process = make_process(popen, timeout_in_seconds=5.0)
    try:
        lines = process.lines()

        assert [next(lines), next(lines), next(lines)] == ["first\n", "second\n", "third\n"]
        assert popen.stdin.closed is True

        stdout.feed(b"fourth\n")
        assert next(lines) == "fourth\n"
    finally:
        process.stop()


def test_a_partial_line_times_out_at_the_absolute_deadline() -> None:
    stdout = FakeReader([b'{"type":'])
    popen = FakePopen(stdout=stdout, returncode=None)
    process = make_process(popen, timeout_in_seconds=0.15)
    try:
        started = time.monotonic()

        with pytest.raises(TimeoutError) as raised:
            next(process.lines())

        elapsed = time.monotonic() - started
        assert "did not answer in time" in str(raised.value)
        assert 0.1 <= elapsed < 1.0
        assert popen.killed is True
    finally:
        process.stop()


def test_verbose_stderr_is_drained_and_capped_while_stdout_is_read() -> None:
    chunk = b"x" * 1024
    stderr = FakeReader([chunk] * 64)
    stderr.finish()
    stdout = FakeReader([b"ok\n"])
    stdout.finish()
    popen = FakePopen(stdout=stdout, stderr=stderr, returncode=0)
    process = make_process(popen)
    try:
        assert list(process.lines()) == ["ok\n"]

        result = process.result()
        assert result.returncode == 0
        assert result.stderr == "x" * MAX_STDERR_BYTES
        assert stderr.total_read == len(chunk) * 64
    finally:
        process.stop()


def test_an_unterminated_final_line_is_yielded_at_eof() -> None:
    stdout = FakeReader([b"last line"])
    stdout.finish()
    popen = FakePopen(stdout=stdout)
    process = make_process(popen)
    try:
        assert list(process.lines()) == ["last line"]
    finally:
        process.stop()


def test_a_utf8_character_split_across_chunks_is_decoded_intact() -> None:
    stdout = FakeReader([b"hola \xc3", b"\xa1\n"])
    stdout.finish()
    popen = FakePopen(stdout=stdout)
    process = make_process(popen)
    try:
        assert list(process.lines()) == ["hola \u00e1\n"]
    finally:
        process.stop()


def test_an_excessive_line_fails_clearly_and_stops_the_program() -> None:
    stdout = FakeReader([b"x" * (MAX_LINE_BYTES + 1)])
    stdout.finish()
    popen = FakePopen(stdout=stdout, returncode=None)
    process = make_process(popen, timeout_in_seconds=5.0)
    try:
        with pytest.raises(OutputLineTooLong) as raised:
            next(process.lines())

        assert str(MAX_LINE_BYTES) in str(raised.value)
        assert popen.killed is True
    finally:
        process.stop()


def test_malformed_utf8_output_fails_closed_and_stops_the_program() -> None:
    stdout = FakeReader([b"bad \xff\n"])
    stdout.finish()
    popen = FakePopen(stdout=stdout, returncode=None)
    process = make_process(popen, timeout_in_seconds=5.0)
    try:
        with pytest.raises(InvalidOutput):
            next(process.lines())

        assert popen.killed is True
    finally:
        process.stop()


def test_stop_kills_the_program_and_ends_both_reader_threads() -> None:
    stdout = FakeReader()
    stderr = FakeReader()
    popen = FakePopen(stdout=stdout, stderr=stderr, returncode=None)
    process = make_process(popen, timeout_in_seconds=5.0)
    try:
        assert stdout.waiting.wait(timeout=1.0)
        assert stderr.waiting.wait(timeout=1.0)

        process.stop()

        assert popen.killed is True
        assert stdout.closed is True
        assert stderr.closed is True
        assert popen.stdin.closed is True
        assert live_planner_readers() == []
    finally:
        process.stop()


def test_send_writes_bytes_without_closing_a_waiting_program_input() -> None:
    stdout = FakeReader()
    popen = FakePopen(stdout=stdout, returncode=None)
    process = make_process(popen, timeout_in_seconds=5.0)
    try:
        process.send("hola\n")

        assert bytes(popen.stdin.data) == b"hola\n"
        assert popen.stdin.flushes == 1
        assert popen.stdin.closed is False

        stdout.feed(b"reply\n")
        lines = process.lines()
        assert next(lines) == "reply\n"
        assert popen.stdin.closed is False
    finally:
        process.stop()

    assert popen.stdin.closed is True
    assert popen.killed is True


def test_stop_wakes_a_consumer_waiting_for_output_and_ends_its_thread() -> None:
    stdout = FakeReader()
    popen = FakePopen(stdout=stdout, returncode=None)
    process = make_process(popen, timeout_in_seconds=5.0)
    outcome: list[str] = []

    def consume() -> None:
        lines = process.lines()
        try:
            outcome.append(next(lines))
        except StopIteration:
            outcome.append("stopped")

    consumer = threading.Thread(target=consume)
    consumer.start()
    try:
        assert stdout.waiting.wait(timeout=1.0)
        process.stop()
        consumer.join(timeout=1.0)

        assert consumer.is_alive() is False
        assert outcome == ["stopped"]
        assert live_planner_readers() == []
    finally:
        process.stop()
