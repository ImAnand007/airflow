from __future__ import annotations

import re

RANGE_TYPE = 4
RANGE_FIELD = re.compile(r"(location|length):\s*(\d+)")


def text_range(location: int, length: int) -> object:
    """Create the platform accessibility value for a UTF-16 range of text."""
    import ApplicationServices as services
    from Foundation import NSRange

    return services.AXValueCreate(services.kAXValueCFRangeType, NSRange(location, length))


def decode_text_range(services: object, value: object) -> tuple[int, int] | None:
    """Read the UTF-16 location and length of a native accessibility text range."""
    if value is None:
        return None

    direct = _direct_numbers(value)
    if direct is not None:
        return direct

    decoded = _service_numbers(services, value)
    if decoded is not None:
        return decoded

    return _described_numbers(value)


def _direct_numbers(value: object) -> tuple[int, int] | None:
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        return _validated(value[0], value[1])
    if isinstance(value, dict):
        return _validated(value.get("location"), value.get("length"))
    if isinstance(value, str):
        return _range_fields(value)

    return None


def _service_numbers(services: object, value: object) -> tuple[int, int] | None:
    read_value = getattr(services, "AXValueGetValue", None)
    if not callable(read_value):
        return None

    range_type = getattr(services, "kAXValueCFRangeType", RANGE_TYPE)
    read_type = getattr(services, "AXValueGetType", None)
    try:
        if callable(read_type) and read_type(value) != range_type:
            return None
        answer = read_value(value, range_type, None)
    except Exception:  # A native value the services cannot decode is read from its description.
        return None

    ok, raw = _answered_value(answer)
    if not ok or raw is None:
        return None

    return _range_numbers(raw)


def _answered_value(answer: object) -> tuple[bool, object]:
    if isinstance(answer, tuple):
        if len(answer) >= 2:
            return bool(answer[0]), answer[1]
        return (bool(answer[0]), None) if answer else (False, None)

    return answer is not None, answer


def _range_numbers(raw: object) -> tuple[int, int] | None:
    if isinstance(raw, (list, tuple)) and len(raw) >= 2:
        return _validated(raw[0], raw[1])
    if isinstance(raw, dict):
        return _validated(raw.get("location"), raw.get("length"))

    return _validated(_member(raw, "location"), _member(raw, "length"))


def _described_numbers(value: object) -> tuple[int, int] | None:
    described = _description(value)
    if described is not None:
        fields = _range_fields(described)
        if fields is not None:
            return fields

    return _validated(_member(value, "location"), _member(value, "length"))


def _description(value: object) -> str | None:
    text = str(value)
    if _range_fields(text) is not None:
        return text
    try:
        import CoreFoundation
        complete = CoreFoundation.CFCopyDescription(value)
    except Exception:  # Outside macOS or for a plain value there is no Core Foundation description.
        return text if "{" in text else None

    return str(complete) if complete is not None else None


def _range_fields(text: str) -> tuple[int, int] | None:
    found = {name: int(number) for name, number in RANGE_FIELD.findall(text)}
    if "location" not in found or "length" not in found:
        return None

    return _validated(found["location"], found["length"])


def _member(raw: object, name: str) -> object:
    member = getattr(raw, name, None)
    if member is None:
        return None
    if not callable(member):
        return member
    try:
        return member()
    except Exception:  # A host range whose accessor fails is an unavailable range.
        return None


def _validated(location: object, length: object) -> tuple[int, int] | None:
    if isinstance(location, bool) or isinstance(length, bool):
        return None
    if not isinstance(location, int) or not isinstance(length, int):
        return None
    if location < 0 or length < 0:
        return None

    return location, length
