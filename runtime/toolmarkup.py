from __future__ import annotations

from .linestream import MAX_ERROR_LENGTH, MAX_ERRORS
from .markup import has_tool_markup
from .markupscan import MarkupScanner

MARKUP_ERROR = "model tool markup is not an action line"


def record_error(errors: list[str], message: str) -> None:
    """Append one bounded parse error while the list has room."""
    if len(errors) < MAX_ERRORS:
        errors.append(message[:MAX_ERROR_LENGTH])


class ToolMarkup:
    def __init__(self) -> None:
        self._is_tainted = False
        self._scanner = MarkupScanner()
        self.errors: list[str] = []

    def chunk(self, delta: str, start: int, end: int) -> None:
        """Scan one piece of the current line for markup."""
        if not self._is_tainted:
            self._scanner.feed(delta, start, end)

    def line_end(self) -> None:
        """Finish markup scanning for the current line."""
        if self._scanner.finish_line():
            self._taint()

    def blocks(self, line: str) -> bool:
        """Whether to withhold this line, recording the first markup violation."""
        if self._is_tainted:
            return True
        if not has_tool_markup(line):
            return False
        self._taint()
        return True

    def _taint(self) -> None:
        if self._is_tainted:
            return
        self._is_tainted = True
        record_error(self.errors, MARKUP_ERROR)
