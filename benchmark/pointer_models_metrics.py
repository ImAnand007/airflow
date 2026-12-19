from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from benchmark.paired import percentile
from benchmark.pointer_models_schema import Frame, Point
from runtime.coordinates import parse_point

CaseKey = tuple[str, str]


@dataclass(frozen=True)
class PairTally:
    wins: int
    losses: int
    ties: int


def parse_prediction(answer: object, grid: tuple[float, float], scene_size: tuple[int, int]) -> Point | None:
    """Convert a raw model answer on its grid to a point in scene pixels.

    Args:
        answer: Raw decoded model answer.
        grid: Width and height of the answer coordinate space.
        scene_size: Width and height of the rendered synthetic scene in pixels.

    Returns:
        The mapped point in scene pixels, or None for an unreadable answer.
    """
    if not isinstance(answer, str):
        return None
    point = parse_point(answer, grid)
    if point is None:
        return None
    width, height = scene_size
    return (
        round(point[0] / grid[0] * width, 3),
        round(point[1] / grid[1] * height, 3),
    )


def expected_center(frame: Frame) -> Point:
    """Return the center point of a target frame."""
    left, top, width, height = frame
    return (left + width / 2.0, top + height / 2.0)


def is_hit(point: Point | None, frame: Frame) -> bool:
    """Return whether a point lies inside a target frame, including its edges."""
    if point is None:
        return False
    left, top, width, height = frame
    return left <= point[0] <= left + width and top <= point[1] <= top + height


def distance_to_center(point: Point | None, frame: Frame) -> float | None:
    """Return the Euclidean distance in pixels from a point to the target center."""
    if point is None:
        return None
    return round(math.dist(point, expected_center(frame)), 3)


def compare_hits(left: Mapping[CaseKey, int], right: Mapping[CaseKey, int]) -> PairTally:
    """Compare two models' hit counts case by case, counting wins for the left model."""
    if set(left) != set(right):
        raise ValueError("models must cover the same scene targets")
    wins = losses = ties = 0
    for key in sorted(left):
        if left[key] > right[key]:
            wins += 1
        elif left[key] < right[key]:
            losses += 1
        else:
            ties += 1
    return PairTally(wins, losses, ties)


def percentile_or_none(values: Sequence[float], percent: float) -> float | None:
    """Return a percentile rounded like paired summaries, or None without values."""
    return percentile(values, percent)


def require_percentile(values: Sequence[float], percent: float) -> float:
    """Return a percentile, failing when no measurement exists."""
    value = percentile(values, percent)
    if value is None:
        raise ValueError("a percentile needs at least one measurement")
    return value
