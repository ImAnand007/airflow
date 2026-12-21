from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .schema import FramePolicy, PixelBox, Thumbnail

if TYPE_CHECKING:
    from PIL import Image

# The grid the changed box is read on: one cell every this many thumbnail pixels. Small enough
# that a control-sized change (a checkbox, a caret line) fills a cell and is not diluted.
GATE_CELL_IN_PIXELS = 4
MAXIMUM_PIXEL_VALUE = 255.0


@dataclass(frozen=True)
class ChangeDecision:
    should_keep: bool
    changed_box: PixelBox | None
    mean_difference: float


class ChangeGate:
    def __init__(self, policy: FramePolicy, clock: Callable[[], float] = time.monotonic) -> None:
        self._policy = policy
        self._clock = clock
        self._last_kept: Thumbnail | None = None
        self._kept_at: float | None = None

    def should_keep(self, thumbnail: Thumbnail) -> bool:
        """Whether this thumbnail would be kept, without recording it."""
        if self._last_kept is None:
            return True

        difference = _difference(thumbnail, self._last_kept, self._policy.change_threshold)
        return difference.should_keep or self._is_heartbeat_due(self._clock())

    def decide(self, thumbnail: Thumbnail) -> ChangeDecision:
        """Whether a picture of this thumbnail is worth keeping, and what changed since the last.

        Args:
            thumbnail: A small grayscale view of the window as it is now.

        Returns:
            Keep or skip, the box that changed on the thumbnail when one did, and the mean
            difference of the whole thumbnail.
        """
        now = self._clock()
        if self._last_kept is None:
            self._record(thumbnail, now)
            return ChangeDecision(True, None, 0.0)

        difference = _difference(thumbnail, self._last_kept, self._policy.change_threshold)
        if not difference.should_keep and not self._is_heartbeat_due(now):
            return difference

        self._record(thumbnail, now)
        return ChangeDecision(True, difference.changed_box, difference.mean_difference)

    def _record(self, thumbnail: Thumbnail, now: float) -> None:
        self._last_kept = thumbnail
        self._kept_at = now

    def _is_heartbeat_due(self, now: float) -> bool:
        return now - self._kept_at >= self._policy.heartbeat_in_seconds


def _difference(thumbnail: Thumbnail, previous: Thumbnail, threshold: float) -> ChangeDecision:
    from PIL import Image, ImageChops, ImageStat

    if thumbnail.size != previous.size:
        return ChangeDecision(True, _whole_box(thumbnail.size), MAXIMUM_PIXEL_VALUE)

    new = Image.frombytes("L", thumbnail.size, thumbnail.pixels)
    old = Image.frombytes("L", previous.size, previous.pixels)
    difference = ImageChops.difference(new, old)
    mean = ImageStat.Stat(difference).mean[0]
    cells = _cell_differences(difference)
    if cells.getextrema()[1] < threshold:
        return ChangeDecision(False, None, mean)

    return ChangeDecision(True, _changed_box(cells, threshold, thumbnail.size), mean)


def _cell_differences(difference: Image.Image) -> Image.Image:
    from PIL import Image

    return difference.convert("F").resize(_cell_grid(difference.size), Image.Resampling.BOX)


def _cell_grid(size: tuple[int, int]) -> tuple[int, int]:
    width, height = size
    return (-(-width // GATE_CELL_IN_PIXELS), -(-height // GATE_CELL_IN_PIXELS))


def _changed_box(cells: Image.Image, threshold: float, size: tuple[int, int]) -> PixelBox | None:
    box = _cell_box(list(cells.get_flattened_data()), cells.size[0], threshold)
    if box is None:
        return None

    left, top, right, bottom = box
    return (left * GATE_CELL_IN_PIXELS, top * GATE_CELL_IN_PIXELS,
            min(right * GATE_CELL_IN_PIXELS, size[0]), min(bottom * GATE_CELL_IN_PIXELS, size[1]))


def _cell_box(values: list[float], columns: int, threshold: float) -> PixelBox | None:
    left = top = columns
    right = bottom = 0
    for index, value in enumerate(values):
        if value < threshold:
            continue

        column, row = index % columns, index // columns
        left, top = min(left, column), min(top, row)
        right, bottom = max(right, column + 1), max(bottom, row + 1)

    if right <= left or bottom <= top:
        return None

    return (left, top, right, bottom)


def _whole_box(size: tuple[int, int]) -> PixelBox:
    return (0, 0, size[0], size[1])
