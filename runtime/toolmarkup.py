from __future__ import annotations

import re

from .linestream import MAX_ERROR_LENGTH, MAX_ERRORS

MARKUP_ERROR = "model tool markup is not an action line"

_PREFIX = re.compile(r"^\s*(?:(?:[-*+]|\d+[.)])\s+)?")
_JSON_START = re.compile(r"^(?:\{|\[\s*(?:$|[{[\"'<]))")
_TAG_START = re.compile(r"[<＜](?:/?[A-Za-z_!?]|/?[|｜]|[/<＜])")
_WRAPPER_START = re.compile(
    r"(?i)^[\s{\[(\"'<＜|｜/]*?(?:dsml|antml|tool[▁_ -]?call(?:s)?|tool[▁_ -]?use|"
    r"function[▁_ -]?call(?:s)?|function\s*=|invoke\b|parameter\b)"
)
_ESCAPED_TAG = re.compile(r"(?i)&\s*(?:lt|#60|#x3c)\s*;")


def _quote_end(line: str, start: int) -> int | None:
    index = start + 1
    while index < len(line):
        if line[index] == "\\":
            index += 2
            continue
        if line[index] == '"':
            return index
        index += 1

    return None


def _unquoted_text(line: str) -> str:
    """The line with its closed double-quoted arguments removed."""
    pieces: list[str] = []
    plain_start = 0
    index = 0
    while index < len(line):
        if line[index] != '"':
            index += 1
            continue
        end = _quote_end(line, index)
        if end is None:
            return line
        pieces.append(line[plain_start:index])
        index = end + 1
        plain_start = index
    pieces.append(line[plain_start:])

    return "".join(pieces)


def _starts_wrapper(text: str) -> bool:
    content = _PREFIX.sub("", text, count=1).strip()
    if _JSON_START.match(content) or _WRAPPER_START.match(content):
        return True
    return content in ("<", "＜", "</", "＜/", "<|", "<｜", "＜|", "＜｜")


def has_tool_markup(line: str) -> bool:
    """Whether a line carries XML, DSML or tool-call markup outside quoted text."""
    outside = _unquoted_text(line)
    if _starts_wrapper(outside) or _ESCAPED_TAG.search(outside):
        return True
    return _TAG_START.search(outside) is not None


def record_error(errors: list[str], message: str) -> None:
    """Append one bounded parse error while the list has room."""
    if len(errors) < MAX_ERRORS:
        errors.append(message[:MAX_ERROR_LENGTH])


class ToolMarkup:
    def __init__(self) -> None:
        self._is_tainted = False
        self.errors: list[str] = []

    def blocks(self, line: str) -> bool:
        """Whether to withhold this line, recording the first markup violation."""
        if self._is_tainted:
            return True
        if not has_tool_markup(line):
            return False
        self._is_tainted = True
        record_error(self.errors, MARKUP_ERROR)
        return True
