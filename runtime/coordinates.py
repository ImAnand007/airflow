from __future__ import annotations

import json
import re

# The grid an answer is read on when the configured one is not two finite positive numbers.
DEFAULT_GRID = (1000.0, 1000.0)
# The tags that open and close a model's reasoning block: the point is read after the end first,
# then before the start; a number only the block mentions is not an answer.
_REASONING_START = "<" + "think" + ">"
_REASONING_END = "<" + "/think" + ">"
# The JSON object or list a pointer model writes its numbers in.
_COORDINATES = re.compile(r"\{[^{}]*\}|\[[^\[\]]*\]")


def parse_point(text: str, grid: tuple[float, float] = DEFAULT_GRID) -> tuple[float, float] | None:
    """The point a pointer model named, before or after any reasoning it wrote.

    Reads the JSON its family usually writes ({"x": int, "y": int}, or x alone holding both
    numbers) and the list of other families: two numbers are a point, four a box whose centre
    is taken. What comes after the last reasoning block is read first, then what comes before
    the first one. Anything else, another count of numbers, a word among them, or a number
    outside `grid`, is None.
    """
    for answer in _answer_segments(text):
        point = _point_named_in(answer, grid)
        if point is not None:
            return point
    return None


def _answer_segments(text: str) -> list[str]:
    """What comes after the last reasoning block and before the first, the former first.

    Nothing before the last end marker counts when the block's own start is not written: a number
    the reasoning only mentions is not an answer.
    """
    answer = text or ""
    if _REASONING_END not in answer:
        return [answer.split(_REASONING_START, 1)[0]]
    after = answer.split(_REASONING_END)[-1]
    before = answer.split(_REASONING_START, 1)[0] if _REASONING_START in answer else ""
    return [after, before]


def _point_named_in(answer: str, grid: tuple[float, float]) -> tuple[float, float] | None:
    """The point the first JSON object or list of this part of an answer names, if it names one."""
    found = _COORDINATES.search(answer)
    if not found:
        return None

    numbers = _answer_numbers(found.group(0))
    if numbers is None:
        return None

    return _point_in_grid(numbers, grid)


def _answer_numbers(answer: str) -> list[float] | None:
    """The numbers a JSON object or list carries, x and y first when it is an object."""
    try:
        parsed = json.loads(answer)
    except ValueError:
        return None
    if isinstance(parsed, dict):
        return _object_numbers(parsed)
    return _flat_numbers(parsed)


def _object_numbers(parsed: dict) -> list[float] | None:
    """x and y of an object; x alone may hold both numbers, as one family answers."""
    if "y" in parsed:
        return _x_and_y(parsed)
    return _x_alone(parsed.get("x"))


def _x_and_y(parsed: dict) -> list[float] | None:
    """The two numbers an object names in x and y, one each; a list in either is not a point."""
    horizontal = _flat_numbers(parsed.get("x"))
    vertical = _flat_numbers(parsed.get("y"))
    if horizontal is None or vertical is None:
        return None
    if len(horizontal) != 1 or len(vertical) != 1:
        return None
    return [horizontal[0], vertical[0]]


def _x_alone(horizontal) -> list[float] | None:
    """The two numbers one family writes in x, with no y beside them."""
    numbers = _flat_numbers(horizontal)
    return numbers if numbers is not None and len(numbers) == 2 else None


def _flat_numbers(value) -> list[float] | None:
    """The numbers of a scalar or a list, in order; None when it holds anything that is not one."""
    if not isinstance(value, list):
        return [float(value)] if _is_number(value) else None
    if not all(_is_number(entry) for entry in value):
        return None
    return [float(entry) for entry in value]


def _is_number(value) -> bool:
    """Whether a value read from an answer is a number rather than a word, a boolean or a structure."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _point_in_grid(numbers: list[float], grid: tuple[float, float]) -> tuple[float, float] | None:
    """The point two numbers name, or the centre of the box four name, inside `grid`."""
    width, height = grid
    if len(numbers) == 2:
        return _inside(numbers[0], numbers[1], grid)
    if len(numbers) != 4:
        return None
    left, top, right, bottom = numbers
    if not (0 <= left <= width and 0 <= right <= width and 0 <= top <= height and 0 <= bottom <= height):
        return None
    if left >= right or top >= bottom:
        return None
    return (left + right) / 2, (top + bottom) / 2


def _inside(x: float, y: float, grid: tuple[float, float]) -> tuple[float, float] | None:
    """(x, y) when it lies in the 0..grid box in each direction, else None."""
    return (x, y) if 0 <= x <= grid[0] and 0 <= y <= grid[1] else None
