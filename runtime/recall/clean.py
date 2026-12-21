from __future__ import annotations

import re

from .. import lang

_BACKTICKS = re.compile(r"`+")
_ROLE_TAG = re.compile(r"<\|[^|>]*\|>")
_ROLE_ELEMENT = re.compile(r"</?\s*(system|assistant|user|human|ai|tool)\s*>", re.IGNORECASE)
_ROLE_PREFIX = re.compile(r"^\s*(system|assistant|user|human|ai|tool)\s*:", re.IGNORECASE)
_HEADING = re.compile(r"^\s*#{1,6}\s+")
_QUOTE = re.compile(r"^\s*>+\s*")
_SEPARATOR = re.compile(r"[-=_~*]{3,}")
_SPACES = re.compile(r"\s+")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_WORD = re.compile(r"[^\W_]+")
_ESCAPES = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;"})


def field_line(text: str) -> str:
    """The untrusted text as one plain line without role, heading, quote or fence markers."""
    cleaned = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _CONTROL.sub(" ", cleaned)
    lines = (_strip_markers(line) for line in cleaned.splitlines())
    return _SPACES.sub(" ", " ".join(line for line in lines if line)).strip()


def words(text: str) -> tuple[str, ...]:
    """The folded whole words of the text, in any language, for key and relevance matching."""
    return tuple(_WORD.findall(lang.fold(field_line(text))))


def normalize_key(text: str) -> str:
    """The canonical key: folded whole words joined by single spaces."""
    return " ".join(words(text))


def escape_field(text: str) -> str:
    """Escape one stored field so it cannot close a data fence or add a marker."""
    return field_line(text).translate(_ESCAPES)


def _strip_markers(line: str) -> str:
    line = _BACKTICKS.sub(" ", line)
    line = _ROLE_TAG.sub(" ", line)
    line = _ROLE_ELEMENT.sub(" ", line)
    line = _HEADING.sub("", line)
    line = _QUOTE.sub("", line)
    line = _ROLE_PREFIX.sub("", line)
    line = _SEPARATOR.sub(" ", line)
    return line.strip()
