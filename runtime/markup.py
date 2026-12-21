from __future__ import annotations

import re

_PREFIX = re.compile(r"^\s*(?:(?:[-*+]|\d+[.)])\s+)?")
_KEYWORD = (
    r"(?:dsml|antml|tool[▁_ -]?call(?:s)?|tool[▁_ -]?use|"
    r"function[▁_ -]?call(?:s)?|function\s*=|invoke\b|parameter\b)"
)
JSON_START = re.compile(r"^(?:\{|\[\s*(?:$|[{[\"'<]))")
TAG_START = re.compile(r"[<＜](?:/?[A-Za-z_!?]|/?[|｜]|[/<＜])")
WRAPPER_START = re.compile(rf"(?i)^[\s{{\[(\"'<＜|｜/]*?{_KEYWORD}")
ESCAPED_TAG = re.compile(r"(?i)&\s*(?:lt|#60|#x3c)\s*;")
WRAPPER_LEADING = frozenset("{[(\"'<＜|｜/")
TAG_NEXT = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_!?|｜/<＜")
ESCAPE_KEYWORDS = ("lt", "#60", "#x3c")
WRAPPER_CANDIDATE_LIMIT = 32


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
            pieces.append(line[plain_start:index])
            return "".join(pieces)
        pieces.append(line[plain_start:index])
        index = end + 1
        plain_start = index
    pieces.append(line[plain_start:])

    return "".join(pieces)


def _starts_wrapper(text: str) -> bool:
    content = _PREFIX.sub("", text, count=1).strip()
    if JSON_START.match(content) or WRAPPER_START.match(content):
        return True
    return content in ("<", "＜", "</", "＜/", "<|", "<｜", "＜|", "＜｜")


def has_tool_markup(line: str) -> bool:
    """Whether a line carries XML, DSML or tool-call markup outside quoted text."""
    outside = _unquoted_text(line)
    if _starts_wrapper(outside) or ESCAPED_TAG.search(outside):
        return True
    return TAG_START.search(outside) is not None
