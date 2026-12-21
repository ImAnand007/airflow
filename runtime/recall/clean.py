from __future__ import annotations

import re
import unicodedata

from .. import lang

_BACKTICKS = re.compile(r"`+")
_ROLE_TAG = re.compile(r"<\|[^|>]*\|>")
_ROLE_ELEMENT = re.compile(r"</?\s*(system|assistant|user|human|ai|tool)\s*>", re.IGNORECASE)
_ROLE_PREFIX = re.compile(r"^\s*(system|assistant|user|human|ai|tool)\s*:", re.IGNORECASE)
_HEADING = re.compile(r"^\s*#{1,6}\s+")
_QUOTE = re.compile(r"^\s*>+\s*")
_SEPARATOR = re.compile(r"[-=_~*]{3,}")
_SPACES = re.compile(r"\s+")
_WORD = re.compile(r"[^\W_]+")
_ESCAPES = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;"})


def field_line(text: str) -> str:
    """The untrusted text as one plain line without role, heading, quote or fence markers."""
    if not isinstance(text, str):
        raise ValueError("recall text must be a string")
    cleaned = _plain_text(text.replace("\r\n", "\n").replace("\r", "\n"))
    lines = (_strip_all_markers(line) for line in cleaned.splitlines())
    joined = _SPACES.sub(" ", " ".join(line for line in lines if line)).strip()
    return _strip_all_markers(joined)


def words(text: str) -> tuple[str, ...]:
    """The folded whole words of the text, in any language, for key and relevance matching."""
    return tuple(_WORD.findall(lang.fold(field_line(text))))


def normalize_key(text: str) -> str:
    """The canonical key: folded whole words joined by single spaces."""
    return " ".join(words(text))


def escape_field(text: str) -> str:
    """Escape one stored field so it cannot close a data fence or add a marker."""
    return field_line(text).translate(_ESCAPES)


def _plain_text(text: str) -> str:
    characters: list[str] = []
    for character in text:
        category = unicodedata.category(character)
        if category == "Cs":
            raise ValueError("recall text holds invalid unicode")
        if character != "\n" and category.startswith("C"):
            characters.append(" ")
        else:
            characters.append(character)
    return "".join(characters)


def _strip_all_markers(line: str) -> str:
    stripped = _strip_markers(line)
    while stripped != line:
        line = stripped
        stripped = _strip_markers(line)
    return stripped


def _strip_markers(line: str) -> str:
    line = _BACKTICKS.sub(" ", line)
    line = _ROLE_TAG.sub(" ", line)
    line = _ROLE_ELEMENT.sub(" ", line)
    line = _HEADING.sub("", line)
    line = _QUOTE.sub("", line)
    line = _ROLE_PREFIX.sub("", line)
    line = _SEPARATOR.sub(" ", line)
    return line.strip()
