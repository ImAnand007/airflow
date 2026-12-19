from __future__ import annotations

import io

MAX_LINE_LENGTH = 64 * 1024
MAX_ERRORS = 16
MAX_ERROR_LENGTH = 200


class LineBuffer:
    def __init__(self) -> None:
        self._buffer = io.StringIO()
        self._line_length = 0
        self._is_discarding = False

    @property
    def text(self) -> str:
        """The text of the unfinished line."""
        return self._buffer.getvalue()

    def append(self, delta: str, start: int, end: int) -> bool:
        """Add one piece of the current line; return False when it overflowed."""
        length = end - start
        if self._is_discarding or length == 0:
            return True
        if self._line_length + length > MAX_LINE_LENGTH:
            self._discard()
            return False

        self._buffer.write(delta[start:end])
        self._line_length += length
        return True

    def take_line(self) -> str | None:
        """Return the completed line, or None when it was empty or discarded."""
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
