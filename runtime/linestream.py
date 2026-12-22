from __future__ import annotations

import io
from typing import Protocol

MAX_LINE_LENGTH = 64 * 1024
MAX_ERRORS = 16
MAX_ERROR_LENGTH = 200


class LineObserver(Protocol):
    def chunk(self, delta: str, start: int, end: int) -> None:
        """Receive one piece of the current line as it arrives."""
        ...

    def line_end(self, line: str) -> None:
        """Receive the end of the current line, and the line when it was short enough to keep."""
        ...


class LineBuffer:
    def __init__(self, observer: LineObserver | None = None) -> None:
        self._buffer = io.StringIO()
        self._line_length = 0
        self._is_discarding = False
        self._observer = observer

    @property
    def text(self) -> str:
        """The text of the unfinished line."""
        return self._buffer.getvalue()

    def append(self, delta: str, start: int, end: int) -> bool:
        """Add one piece of the current line; return False when it overflowed."""
        length = end - start
        if length == 0:
            return True
        if self._observer is not None:
            self._observer.chunk(delta, start, end)
        if self._is_discarding:
            return True
        if self._line_length + length > MAX_LINE_LENGTH:
            self._discard()
            return False

        self._buffer.write(delta[start:end])
        self._line_length += length
        return True

    def take_line(self) -> str | None:
        """Return the completed line, or None when it was empty or discarded."""
        if self._observer is not None:
            self._observer.line_end(self.text)
        if self._is_discarding:
            self._is_discarding = False
            return None
        if self._line_length == 0:
            return None

        line = self._buffer.getvalue()
        self._reset()
        return line

    def _discard(self) -> None:
        self._reset()
        self._is_discarding = True

    def _reset(self) -> None:
        self._buffer = io.StringIO()
        self._line_length = 0
