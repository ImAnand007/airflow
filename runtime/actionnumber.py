from __future__ import annotations

from .actionpatterns import MAX_NUMBER_DIGITS, NUMBER
from .linestream import MAX_ERROR_LENGTH


class ParseError(ValueError):
    pass


def line_excerpt(raw: str) -> str:
    """The start of a line, quoted, short enough for an error."""
    limit = MAX_ERROR_LENGTH // 10
    return repr(raw) if len(raw) <= limit else repr(raw[:limit]) + "..."


def parse_number(text: str, shown: str, allow_sign: bool = False) -> int:
    """A bounded whole number, refusing a sign unless one is allowed."""
    match = NUMBER.fullmatch(text)
    if match is None or (match["sign"] and not allow_sign) or len(match["digits"]) > MAX_NUMBER_DIGITS:
        raise ParseError(f"number exceeds {MAX_NUMBER_DIGITS} digits or is malformed: {shown}")
    return int(text)
