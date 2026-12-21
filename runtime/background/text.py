from __future__ import annotations

from ..backgroundedit import attribute_text as field_text
from ..effects import TextState
from ..host import text as host_text
from .schema import Accessibility

SELECTION_RANGE_ATTRIBUTE = "AXSelectedTextRange"
ROLE_ATTRIBUTE = "AXRole"
SELECTED_TEXT_ATTRIBUTE = "AXSelectedText"


def read_text_state(accessibility: Accessibility, handle: object) -> TextState:
    """Read a control's value, selection and caret as plain text state."""
    try:
        value = field_text(accessibility, handle)
        selected = field_text(accessibility, handle, SELECTED_TEXT_ATTRIBUTE)
        raw_range = _raw_attribute(accessibility, handle, SELECTION_RANGE_ATTRIBUTE)
        selection = _text_selection(value, raw_range, getattr(accessibility, "AS", None))
        is_stale = not _has_role(accessibility, handle)
    except Exception:  # Text that cannot be read whole cannot be verified.
        return TextState(is_stale=not _has_role(accessibility, handle))

    return TextState(value=value, selected=selected, selection=selection, is_stale=is_stale)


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


def _text_selection(value: str | None, raw: object,
                   services: object | None) -> tuple[int, int] | None:
    if value is None:
        return None

    numbers = host_text.decode_text_range(services, raw)
    if numbers is None:
        return None

    location, length = numbers
    units = _utf16_units(value)
    if location < 0 or length < 0 or location + length > units:
        return None

    start = _code_point_index(value, location)
    end = _code_point_index(value, location + length)
    if start is None or end is None:
        return None

    return start, end - start


def _utf16_units(value: str) -> int:
    return sum(2 if ord(character) > 0xFFFF else 1 for character in value)


def _code_point_index(value: str, offset: int) -> int | None:
    units = 0
    for index, character in enumerate(value):
        if units == offset:
            return index
        units += 2 if ord(character) > 0xFFFF else 1
        if units > offset:
            return None

    return len(value) if units == offset else None
