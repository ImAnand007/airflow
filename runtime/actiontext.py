from __future__ import annotations

import re
from collections.abc import Iterable

WRITING_VERBS = frozenset({"type", "copy", "select_text"})     # their text has lines and cells; an address, a path or a name has none

LAST_PLUS = re.compile(r"^((?:(?:cmd|command|shift|alt|option|opt|ctrl|control)\+)*)\+$")

_ESCAPED_CHARACTER = re.compile(r'\\([\\"])')
_ESCAPED_WRITING = re.compile(r'\\([\\"nt])')
_MOVING_CHARACTERS: dict[str, str] = {"n": "\n", "t": "\t"}

_QUOTED_ESCAPES: dict[str, str] = {
    "\\": "\\\\",
    '"': '\\"',
    "\n": "\\n",
    "\r": "\\r",
    "\v": "\\v",
    "\f": "\\f",
    "\x1c": "\\x1c",
    "\x1d": "\\x1d",
    "\x1e": "\\x1e",
    "\x85": "\\x85",
    "\u2028": "\\u2028",
    "\u2029": "\\u2029",
}

_LINE_BREAK_ESCAPES: dict[str, str] = {
    character: escaped
    for character, escaped in _QUOTED_ESCAPES.items()
    if character not in ('\\', '"')
}


def escape(text: str) -> str:
    """Escape quoted text so it stays on one action line."""
    return "".join(_QUOTED_ESCAPES.get(character, character) for character in text)


def escape_line_breaks(text: str) -> str:
    """Escape line breaks in bare action text."""
    return "".join(_LINE_BREAK_ESCAPES.get(character, character) for character in text)


def unescape(text: str, verb: str = "") -> str:
    """Decode quoted escapes, and the line breaks and tabs of a text to write, leaving other backslashes literal."""
    escaped = _ESCAPED_WRITING if verb in WRITING_VERBS else _ESCAPED_CHARACTER

    return escaped.sub(lambda found: _MOVING_CHARACTERS.get(found[1], found[1]), text)


def quoted_line(head: str, parts: Iterable[str | None]) -> str:
    """A line of these first words and then each part between quotes."""
    return " ".join([head, *(f'"{escape(part or "")}"' for part in parts)])


def as_shown(label: str) -> str:
    """The name of a control as the screen shows it: the request escapes the marks a model may copy with it."""
    return label.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def compact_combo(combo: str) -> str:
    """A key combo in one form, with a plus that is itself the key spelled out: `cmd++` is `cmd+plus`."""
    return LAST_PLUS.sub(r"\1plus", combo.lower().replace(" ", ""))
