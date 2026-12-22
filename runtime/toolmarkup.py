from __future__ import annotations

from .linerepair import inside_tag
from .linestream import MAX_ERROR_LENGTH, MAX_ERRORS
from .markupscan import MarkupScanner

MARKUP_ERROR = "model tool markup is not an action line"


def record_error(errors: list[str], message: str) -> None:
    """Append one bounded parse error while the list has room."""
    if len(errors) < MAX_ERRORS:
        errors.append(message[:MAX_ERROR_LENGTH])


def has_tool_markup(line: str) -> bool:
    """Whether a line carries XML, DSML or tool-call markup outside quoted text."""
    scanner = MarkupScanner()
    scanner.feed(line, 0, len(line))
    return scanner.finish_line()


class ToolMarkup:
    def __init__(self) -> None:
        self._is_tainted = False
        self._scanner = MarkupScanner()
        self.errors: list[str] = []

    def chunk(self, delta: str, start: int, end: int) -> None:
        """Scan one piece of the current line for markup."""
        if not self._is_tainted:
            self._scanner.feed(delta, start, end)

    def line_end(self, line: str) -> None:
        """Finish markup scanning for the current line; an action line inside one bare tag is read as that line."""
        if self._scanner.finish_line() and inside_tag(line) is None:
            self._taint()

    def blocks(self) -> bool:
        """Whether to withhold lines after markup tainted the reply."""
        return self._is_tainted

    def _taint(self) -> None:
        if self._is_tainted:
            return
        self._is_tainted = True
        record_error(self.errors, MARKUP_ERROR)
