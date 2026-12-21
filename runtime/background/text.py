from __future__ import annotations

import re

from ..backgroundedit import attribute_text as field_text
from ..effects import TextState
from .schema import Accessibility

SELECTION_RANGE_ATTRIBUTE = "AXSelectedTextRange"
ROLE_ATTRIBUTE = "AXRole"
RANGE_FIELD = re.compile(r"(location|length):\s*(\d+)")


def read_text_state(accessibility: Accessibility, handle: object) -> TextState:
    """Read a control's value, selection and caret as plain text state."""
    value = field_text(accessibility, handle)
    selected = field_text(accessibility, handle, "AXSelectedText")
    raw_range = _raw_attribute(accessibility, handle, SELECTION_RANGE_ATTRIBUTE)
    selection = _text_selection(value, raw_range)

    return TextState(value=value, selected=selected, selection=selection,
                     is_stale=not _has_role(accessibility, handle))


def _has_role(accessibility: Accessibility, handle: object) -> bool:
    try:
        return accessibility.attr_raw(handle, ROLE_ATTRIBUTE) is not None
    except Exception:  # A role that cannot be read is not a target that can be trusted.
        return False


def _raw_attribute(accessibility: Accessibility, handle: object, name: str) -> object:
    try:
        raw = accessibility.attr_raw(handle, name)
    except Exception:  # A failed raw read falls back to the converted one.
        raw = None
    if raw is not None:
        return raw

    try:
        return accessibility.attr(handle, name)
    except Exception:
        return None


def _text_selection(value: str | None, raw: object) -> tuple[int, int] | None:
    if value is None:
        return None

    numbers = _range_numbers(raw)
    if numbers is None:
        return None

    location, length = numbers
    if location < 0 or length < 0 or location + length > _utf16_units(value):
        return None

    start = _code_point_index(value, location)
    end = _code_point_index(value, location + length)
    return start, end - start


def _range_numbers(raw: object) -> tuple[int, int] | None:
    if isinstance(raw, (list, tuple)) and len(raw) >= 2:
        location, length = raw[0], raw[1]
    elif isinstance(raw, dict):
        location, length = raw.get("location"), raw.get("length")
    elif isinstance(raw, str):
        found = {name: int(number) for name, number in RANGE_FIELD.findall(raw)}
        location, length = found.get("location"), found.get("length")
    else:
        location, length = _member(raw, "location"), _member(raw, "length")

    if isinstance(location, bool) or isinstance(length, bool):
        return None
    if not isinstance(location, int) or not isinstance(length, int):
        return None

    return location, length


def _member(raw: object, name: str) -> object:
    member = getattr(raw, name, None)
    if member is None:
        return None
    try:
        return member() if callable(member) else member
    except Exception:  # A host range whose accessor fails is an unavailable selection.
        return None


def _utf16_units(value: str) -> int:
    return sum(2 if ord(character) > 0xFFFF else 1 for character in value)


def _code_point_index(value: str, offset: int) -> int:
    units = 0
    for index, character in enumerate(value):
        if units >= offset:
            return index
        units += 2 if ord(character) > 0xFFFF else 1

    return len(value)
