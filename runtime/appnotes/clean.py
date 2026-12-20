from __future__ import annotations

import re

_BACKTICKS = re.compile(r"`+")
_ROLE_TAG = re.compile(r"<\|[^|>]*\|>")
_ROLE_ELEMENT = re.compile(r"</?\s*(system|assistant|user|human|ai|tool)\s*>", re.IGNORECASE)
_ROLE_PREFIX = re.compile(r"^\s*(system|assistant|user|human|ai|tool)\s*:", re.IGNORECASE)
_HEADING = re.compile(r"^\s*#{1,6}\s+")
_QUOTE = re.compile(r"^\s*>+\s*")
_SEPARATOR = re.compile(r"[-=_~*]{3,}")
_SPACES = re.compile(r"\s+")


def note_line(text: str) -> str:
    """The note as one plain line, so it can only read as the user's own words.

    Every newline becomes a space, and code fences, role tags, heading markers, quote markers and
    separator runs are dropped: nothing that is left can open a new role or look like a heading,
    a quote or a rule of its own.
    """
    lines = (_strip_markers(line) for line in str(text or "").splitlines())
    return _SPACES.sub(" ", " ".join(line for line in lines if line)).strip()


def _strip_markers(line: str) -> str:
    line = _BACKTICKS.sub(" ", line)
    line = _ROLE_TAG.sub(" ", line)
    line = _ROLE_ELEMENT.sub(" ", line)
    line = _HEADING.sub("", line)
    line = _QUOTE.sub("", line)
    line = _ROLE_PREFIX.sub("", line)
    line = _SEPARATOR.sub(" ", line)
    return line.strip()
