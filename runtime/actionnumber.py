from __future__ import annotations

import re

from .actionpatterns import MAX_NUMBER_DIGITS, MOST_TIMES, NUMBER, SECONDS, TIMES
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


def split_times(text: str) -> tuple[str, int]:
    """What a key or scroll line names, and how many times it is done: ("down", 5) for "down x5"."""
    match = TIMES.match(text.strip().lower())
    if match is None:
        return text, 1

    times = parse_number(match["times"], line_excerpt(text))
    if not 1 <= times <= MOST_TIMES:
        raise ParseError(f"a line is done from 1 to {MOST_TIMES} times: {line_excerpt(text)}")

    return match["what"], times


def parse_seconds(text: str, shown: str) -> str:
    """The seconds a timed wait names, written one way whatever the line did."""
    match = SECONDS.fullmatch(text)
    if match is None or not match["seconds"].strip("."):
        raise ParseError(f"wait takes nothing, or a number of seconds: {shown}")
    return f"{float(match['seconds']):g}"


def parse_points(text: str, shown: str) -> tuple[tuple[int, int], ...]:
    """The points of a run of numbers, two by two.

    Args:
        text: The numbers as the planner wrote them, an even count of them.
        shown: The line for the message of an error.
    """
    numbers = [parse_number(each, shown) for each in re.findall(r"\d+", text)]

    return tuple(zip(numbers[::2], numbers[1::2], strict=True))
