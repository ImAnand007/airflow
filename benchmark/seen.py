from __future__ import annotations

from runtime import lang as L

Reading = tuple[str, list[float]]
Box = list[float]
Verdict = tuple[bool, str]

MIN_OVERLAP_SHARE = 1.0 / 3.0
_MISSING = ""


def find_box(readings: list[Reading], text: str) -> Box | None:
    """The box of the first reading that contains `text`, case and accents ignored."""
    wanted = L.fold(text)
    for reading, box in readings:
        if wanted in L.fold(reading):
            return box
    return None


def _horizontal_overlap(first: Box, second: Box) -> float:
    left = max(first[0], second[0])
    right = min(first[0] + first[2], second[0] + second[2])
    return max(0.0, right - left)


def _vertical_overlap(first: Box, second: Box) -> float:
    top = max(first[1], second[1])
    bottom = min(first[1] + first[3], second[1] + second[3])
    return max(0.0, bottom - top)


def _shares_a_third(overlap: float, narrower: float) -> bool:
    return narrower > 0 and overlap >= narrower * MIN_OVERLAP_SHARE


def _missing_text(first: str, second: str, first_box: Box | None, second_box: Box | None) -> str:
    if first_box is None and second_box is None:
        return f"nothing on the screen says {first!r} or {second!r}"
    if first_box is None:
        return f"nothing on the screen says {first!r}"
    if second_box is None:
        return f"nothing on the screen says {second!r}"
    return _MISSING


def check_has(readings: list[Reading], texts: list[str]) -> Verdict:
    """Every listed text is visible somewhere on the screen."""
    for text in texts:
        if find_box(readings, text) is None:
            return False, f"nothing on the screen says {text!r}"
    return True, ""


def check_lacks(readings: list[Reading], texts: list[str]) -> Verdict:
    """None of the listed texts is visible."""
    for text in texts:
        if find_box(readings, text) is not None:
            return False, f"the screen still says {text!r}"
    return True, ""


def check_below(readings: list[Reading], pair: list[str]) -> Verdict:
    """The first text is lower than the second and the two overlap horizontally."""
    first, second = pair
    first_box = find_box(readings, first)
    second_box = find_box(readings, second)
    if first_box is None or second_box is None:
        return False, _missing_text(first, second, first_box, second_box)
    if first_box[1] <= second_box[1]:
        return False, f"{first!r} is not below {second!r}: it is {second_box[1] - first_box[1]:.0f} points above it"
    overlap = _horizontal_overlap(first_box, second_box)
    if not _shares_a_third(overlap, min(first_box[2], second_box[2])):
        return False, f"{first!r} is not below {second!r}: the two do not overlap horizontally"
    return True, ""


def check_right_of(readings: list[Reading], pair: list[str]) -> Verdict:
    """The first text is to the right of the second and the two overlap vertically."""
    first, second = pair
    first_box = find_box(readings, first)
    second_box = find_box(readings, second)
    if first_box is None or second_box is None:
        return False, _missing_text(first, second, first_box, second_box)
    if first_box[0] <= second_box[0]:
        return False, (f"{first!r} is not to the right of {second!r}: "
                       f"it is {second_box[0] - first_box[0]:.0f} points to the left of it")
    overlap = _vertical_overlap(first_box, second_box)
    if not _shares_a_third(overlap, min(first_box[3], second_box[3])):
        return False, f"{first!r} is not to the right of {second!r}: the two do not overlap vertically"
    return True, ""


_CHECKS = (("has", check_has), ("lacks", check_lacks), ("below", check_below), ("right_of", check_right_of))


def evaluate(readings: list[Reading], spec: dict) -> Verdict:
    """Run the checks a seen_text mapping asks for, in order: has, lacks, below, right_of."""
    for name, check in _CHECKS:
        arg = spec.get(name)
        if not arg:
            continue
        ok, why = check(readings, arg)
        if not ok:
            return False, why
    return True, ""
