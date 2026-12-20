from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from math import hypot

Point = tuple[int, int]
RADIUS_POINTS = 36
FAINT_CHANGE = 16
MIN_PATCH_SUM = 4 * 66
CHANNELS = 3
TRACE_INTERVALS = 5


@dataclass(frozen=True)
class Gesture:
    start: Point
    destination: Point

    def changed(self, before: bytes, after: bytes, size: Point, points: Point) -> bool:
        """Require a patch at the endpoint or a thin stroke following the requested drag."""
        if before == after:
            return False

        width, height = size
        across, down = points
        columns = _bounds(self.destination[0], across, width)
        rows = _bounds(self.destination[1], down, height)
        deltas = {(column, row): _difference(before, after, (row * width + column) * CHANNELS)
                  for row in rows for column in columns}
        changes = {point: delta for point, delta in deltas.items() if delta > FAINT_CHANGE}

        return _has_patch(changes) or self._has_trace(changes.keys(), size, points)

    def _has_trace(self, changed: Collection[Point], size: Point, points: Point) -> bool:
        x, y = self.destination
        dx, dy = self.start[0] - x, self.start[1] - y
        distance = hypot(dx, dy)
        if distance < RADIUS_POINTS or not changed:
            return False

        step = RADIUS_POINTS / (distance * TRACE_INTERVALS)
        for index in range(TRACE_INTERVALS + 1):
            column = int((x + index * step * dx) * size[0] / points[0])
            row = int((y + index * step * dy) * size[1] / points[1])
            if not _has_neighbor(changed, column, row):
                return False

        return True


def _bounds(position: int, points: int, samples: int) -> range:
    if not 0 <= position <= points:
        return range(0)

    start = (position - RADIUS_POINTS) * samples // points
    end = (position + RADIUS_POINTS) * samples // points
    return range(max(0, start), min(samples, end + 1))


def _difference(before: bytes, after: bytes, index: int) -> int:
    return max(abs(before[index] - after[index]),
               abs(before[index + 1] - after[index + 1]),
               abs(before[index + 2] - after[index + 2]))


def _has_neighbor(changed: Collection[Point], column: int, row: int) -> bool:
    return any((column + x, row + y) in changed for x in (-1, 0, 1) for y in (-1, 0, 1))


def _has_patch(changes: dict[Point, int]) -> bool:
    if len(changes) < 4:
        return False

    for column, row in changes:
        square = (changes[column, row], changes.get((column + 1, row), 0),
                  changes.get((column, row + 1), 0), changes.get((column + 1, row + 1), 0))
        if not all(square):
            continue

        # A two-point caret split across adjacent cells can fill half a four-cell patch.
        if sum(square) >= MIN_PATCH_SUM or all((column + x, row + y) in changes for x in range(3) for y in range(3)):
            return True

    return False
