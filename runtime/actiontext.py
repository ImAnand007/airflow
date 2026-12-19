from __future__ import annotations

import re

_ESCAPED_CHARACTER = re.compile(r'\\([\\"])')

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


def unescape(text: str) -> str:
    """Decode quoted escapes while leaving other backslash sequences literal."""
    return _ESCAPED_CHARACTER.sub(r"\1", text)
