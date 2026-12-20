from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime.errors import Interrupted
from runtime.interruption import guarded_lines


class ClosableLines:
    def __init__(self, lines: list[str]) -> None:
        self._lines = list(lines)
        self._index = 0
        self.closes = 0

    def __iter__(self) -> Iterator[str]:
        return self

    def __next__(self) -> str:
        if self._index >= len(self._lines):
            raise StopIteration
        line = self._lines[self._index]
        self._index += 1
        return line

    def close(self) -> None:
        self.closes += 1


def test_guard_failure_closes_the_source_iterator() -> None:
    lines = ClosableLines(["one", "two"])
    current = {"value": True}

    def check_current() -> None:
        if not current["value"]:
            raise Interrupted("The request changed")

    stream = guarded_lines(lines, check_current)
    assert next(stream) == "one"
    current["value"] = False

    with pytest.raises(Interrupted):
        next(stream)

    assert lines.closes == 1


def test_caller_cancellation_closes_the_source_iterator() -> None:
    lines = ClosableLines(["one", "two"])
    stream = guarded_lines(lines, lambda: None)
    assert next(stream) == "one"

    stream.close()

    assert lines.closes == 1


def test_exhausted_stream_closes_the_source_iterator_once() -> None:
    lines = ClosableLines(["one"])
    stream = guarded_lines(lines, lambda: None)

    assert list(stream) == ["one"]
    stream.close()

    assert lines.closes == 1


def test_iterable_without_close_is_still_forwarded() -> None:
    assert list(guarded_lines(["one", "two"], lambda: None)) == ["one", "two"]
