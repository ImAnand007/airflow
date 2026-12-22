from __future__ import annotations

import math
from collections.abc import Callable

from runtime.wiretypes import WireError

MAXIMUM_SINGLE_LINE_LENGTH = 200
MAXIMUM_DOLLARS = 1000.0


def encode_utf8(value: object, where: str) -> bytes:
    """Encode a string as strict UTF-8, rejecting invalid Unicode."""
    if not isinstance(value, str):
        raise WireError(f"{where} must be a string")

    return _encode_text(value, where)


def read_string(value: object, where: str) -> str:
    """Check that a value is a string of valid Unicode and return it."""
    if not isinstance(value, str):
        raise WireError(f"{where} must be a string")

    _encode_text(value, where)

    return value


def read_boolean(value: object, where: str) -> bool:
    """Check that a value is a boolean and return it."""
    if not isinstance(value, bool):
        raise WireError(f"{where} must be a boolean")

    return value


def read_integer(value: object, where: str) -> int:
    """Check that a value is an integer and not a boolean and return it."""
    if not isinstance(value, int) or isinstance(value, bool):
        raise WireError(f"{where} must be an integer")

    return value


def read_positive_integer(value: object, where: str) -> int:
    """Check that a value is a positive integer and return it."""
    number = read_integer(value, where)
    if number < 1:
        raise WireError(f"{where} must be positive")

    return number


def read_number(value: object, where: str) -> float:
    """Convert a value to a finite float, rejecting overflow and non-numbers."""
    number = _finite_float(value)
    if number is None:
        raise WireError(f"{where} must be a finite number")

    return number


def read_enum(value: object, choices: tuple[str, ...], where: str) -> str:
    """Check that a value is one of the allowed strings and return it."""
    text = read_string(value, where)
    if text not in choices:
        raise WireError(f"{where} must be one of {', '.join(choices)}")

    return text


def read_unit(value: object, where: str) -> float:
    """Check that a value is a finite number between 0 and 1 and return it."""
    number = read_number(value, where)
    if not 0.0 <= number <= 1.0:
        raise WireError(f"{where} must be between 0 and 1")

    return number


def read_dollars(value: object, where: str) -> float:
    """Check that a value is a finite amount of dollars within the accepted range and return it."""
    amount = read_number(value, where)
    if not 0.0 <= amount <= MAXIMUM_DOLLARS:
        raise WireError(f"{where} must be between 0 and {MAXIMUM_DOLLARS:g}")

    return amount


def read_single_line(value: object, where: str) -> str:
    """Check that a value is one printable line of bounded length and return it."""
    text = read_string(value, where)
    if len(text) > MAXIMUM_SINGLE_LINE_LENGTH:
        raise WireError(f"{where} must be at most {MAXIMUM_SINGLE_LINE_LENGTH} characters")
    if any(not character.isprintable() for character in text):
        raise WireError(f"{where} must be a single line with no control characters")

    return text


def read_strings(value: object, where: str) -> tuple[str, ...]:
    """Check that a value is a list or tuple of valid strings and return a tuple."""
    if not isinstance(value, (list, tuple)) or not all(isinstance(entry, str) for entry in value):
        raise WireError(f"{where} must be a list of strings")

    for entry in value:
        _encode_text(entry, where)

    return tuple(value)


def read_frame(value: object, where: str) -> tuple[float, ...]:
    """Check that a value is a list or tuple of four finite numbers and return a tuple."""
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise WireError(f"{where} must be four numbers")

    frame: list[float] = []
    for entry in value:
        number = _finite_float(entry)
        if number is None:
            raise WireError(f"{where} must be four numbers")
        frame.append(number)

    return tuple(frame)


SIMPLE_READERS: dict[str, Callable[[object, str], object]] = {
    "string": read_string,
    "single_line": read_single_line,
    "boolean": read_boolean,
    "integer": read_integer,
    "number": read_number,
    "positive_integer": read_positive_integer,
    "languages": read_strings,
    "strings": read_strings,
    "unit": read_unit,
    "dollars": read_dollars,
    "enum": read_string,
}


def _encode_text(text: str, where: str) -> bytes:
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError as error:
        raise WireError(f"{where} must be valid Unicode") from error


def _finite_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None

    try:
        number = float(value)
    except OverflowError:
        return None

    if not math.isfinite(number):
        return None

    return number
