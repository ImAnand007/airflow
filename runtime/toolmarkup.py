from __future__ import annotations

from .linerepair import tagged_line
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
        self._open_tag: str | None = None
        self._scanner = MarkupScanner()
        self.errors: list[str] = []

    def chunk(self, delta: str, start: int, end: int) -> None:
        """Scan one piece of the current line for markup."""
        if not self._is_tainted:
            self._scanner.feed(delta, start, end)

    def line_end(self, line: str) -> None:
        """Finish markup scanning for the current line; the action lines inside one bare tag are read as they are."""
        if self._scanner.finish_line() and not self._follows_bare_tag(line):
            self._taint()

    def blocks(self) -> bool:
        """Whether to withhold lines after markup tainted the reply."""
        return self._is_tainted

    def _follows_bare_tag(self, line: str) -> bool:
        """Whether the tags of a line only open one bare tag, or close the one that is open."""
        tagged = tagged_line(line)
        if tagged is None or (tagged.opens and self._open_tag):
            return False

        opened = tagged.opens or self._open_tag
        if tagged.closes and tagged.closes != opened:
            return False

        self._open_tag = None if tagged.closes else opened

        return True

    def _taint(self) -> None:
        if self._is_tainted:
            return
        self._is_tainted = True
        record_error(self.errors, MARKUP_ERROR)
