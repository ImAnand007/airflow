from __future__ import annotations

import threading
from collections import deque
from typing import Sequence

import pytest

from runtime.providers.linepipe import LinePipe


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class FakeReader:
    def __init__(self, chunks: Sequence[bytes] = ()) -> None:
        self._chunks: deque[bytes] = deque(chunks)
        self._condition = threading.Condition()
        self._is_finished = False
        self._is_closed = False

    def finish(self) -> None:
        with self._condition:
            self._is_finished = True
            self._condition.notify_all()

    def read1(self, size: int) -> bytes:
        with self._condition:
            while not self._chunks and not self._is_finished and not self._is_closed:
                self._condition.wait()
            if self._is_closed or not self._chunks:
                return b""
            chunk = self._chunks.popleft()
            if len(chunk) > size:
                self._chunks.appendleft(chunk[size:])
                chunk = chunk[:size]
            return chunk

    def close(self) -> None:
        with self._condition:
            self._is_closed = True
            self._condition.notify_all()


def make_pipe(stdout: FakeReader, clock: FakeClock | None = None) -> LinePipe:
    return LinePipe(stdout, FakeReader(), clock=clock if clock is not None else FakeClock())


def test_a_trailing_partial_line_is_still_yielded_at_eof() -> None:
    stdout = FakeReader([b"first\nlast"])
    stdout.finish()
    pipe = make_pipe(stdout)
    try:
        assert list(pipe.lines()) == ["first\n", "last"]
    finally:
        pipe.close()


def test_a_buffered_complete_line_is_not_yielded_after_close() -> None:
    stdout = FakeReader([b"first\nsecond\n"])
    pipe = make_pipe(stdout)
    try:
        lines = pipe.lines()
        assert next(lines) == "first\n"

        pipe.close()

        with pytest.raises(StopIteration):
            next(lines)
    finally:
        pipe.close()


def test_a_trailing_partial_line_is_not_yielded_after_close() -> None:
    stdout = FakeReader([b"first\nlast"])
    pipe = make_pipe(stdout)
    try:
        lines = pipe.lines()
        assert next(lines) == "first\n"

        pipe.close()

        with pytest.raises(StopIteration):
            next(lines)
    finally:
        pipe.close()


def test_a_buffered_complete_line_is_not_yielded_after_the_deadline() -> None:
    stdout = FakeReader([b"first\nsecond\n"])
    clock = FakeClock()
    pipe = make_pipe(stdout, clock)
    try:
        lines = pipe.lines(deadline=10.0)
        assert next(lines) == "first\n"

        clock.now = 11.0

        with pytest.raises(TimeoutError):
            next(lines)
    finally:
        pipe.close()


def test_a_trailing_partial_line_is_not_yielded_after_the_deadline() -> None:
    stdout = FakeReader([b"first\nlast"])
    stdout.finish()
    clock = FakeClock()
    pipe = make_pipe(stdout, clock)
    try:
        lines = pipe.lines(deadline=10.0)
        assert next(lines) == "first\n"

        clock.now = 11.0

        with pytest.raises(TimeoutError):
            next(lines)
    finally:
        pipe.close()


def test_buffered_output_is_not_yielded_when_the_deadline_already_passed() -> None:
    stdout = FakeReader([b"first\n"])
    clock = FakeClock()
    clock.now = 11.0
    pipe = make_pipe(stdout, clock)
    try:
        with pytest.raises(TimeoutError):
            next(pipe.lines(deadline=10.0))
    finally:
        pipe.close()
