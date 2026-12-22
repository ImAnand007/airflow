from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..frames.schema import PixelBox, Thumbnail
from .schema import Region, View

if TYPE_CHECKING:
    from PIL import Image

MEANINGFUL_CHANGE_LEVELS = 12
MAX_CARET_WIDTH_POINTS = 3
MAX_CARET_HEIGHT_POINTS = 40


@dataclass(frozen=True)
class _Identity:
    number: int
    frame: Region
    size: tuple[int, int]


@dataclass(frozen=True)
class _Tracked:
    identity: _Identity
    initial: Image.Image


class Motion:
    def __init__(self, initial: View) -> None:
        self._tracked: _Tracked | None = None
        self._difference: Image.Image | None = None
        self._has_changed = False
        self._latest: Image.Image | None = None
        self._has_moved = False
        if isinstance(initial, View):
            self._tracked = _tracked_view(initial)

    def observe(self, view: View | None) -> None:
        """Add a view to the cumulative motion history, or lose the watch permanently."""
        tracked = self._tracked
        if tracked is None:
            return

        if not isinstance(view, View):
            self._lose()
            return

        observed = _tracked_view(view)
        if observed is None or observed.identity != tracked.identity:
            self._lose()
            return

        from PIL import ImageChops

        step = ImageChops.difference(observed.initial, self._latest or tracked.initial)
        self._has_moved = self._has_moved or _largest_change(step) >= MEANINGFUL_CHANGE_LEVELS
        self._latest = observed.initial
        difference = ImageChops.difference(observed.initial, tracked.initial)
        if self._difference is None:
            self._difference = difference
        else:
            self._difference = ImageChops.lighter(self._difference, difference)

        if not self._has_changed and _largest_change(self._difference) >= MEANINGFUL_CHANGE_LEVELS:
            self._has_changed = True

    def take_moved(self) -> bool:
        """Whether anything was drawn between two views since the last time this was taken."""
        moved, self._has_moved = self._has_moved or self.is_lost(), False

        return moved

    def is_current(self, regions: tuple[Region, ...]) -> bool:
        """Check identity and meaningful cumulative change inside each mapped region."""
        tracked = self._tracked
        if tracked is None or not isinstance(regions, tuple):
            return False
        if not regions:
            return True

        return all(self._is_region_current(region, tracked) for region in regions)

    def has_changed(self) -> bool:
        """Whether a meaningful pixel change occurred or the watch was lost."""
        return self._tracked is None or self._has_changed

    def only_caret(self, region: Region) -> bool:
        """Recognize one narrow vertical change inside a revalidated text editor."""
        if self._tracked is None or self._difference is None:
            return False
        identity = self._tracked.identity
        box = _mapped_box(region, identity.frame, identity.size)
        if box is None:
            return False

        pixels = self._difference.crop(box)
        bounds = pixels.point(lambda value: 255 if value >= MEANINGFUL_CHANGE_LEVELS else 0).getbbox()
        if bounds is None:
            return False
        width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
        scale_x = identity.size[0] / identity.frame[2]
        scale_y = identity.size[1] / identity.frame[3]
        return (width <= math.ceil(MAX_CARET_WIDTH_POINTS * scale_x) + 1
                and height >= 2 * width and height <= math.ceil(MAX_CARET_HEIGHT_POINTS * scale_y) + 1)

    def is_lost(self) -> bool:
        """Whether the view identity was lost permanently."""
        return self._tracked is None

    def _is_region_current(self, region: Region, tracked: _Tracked) -> bool:
        box = _mapped_box(region, tracked.identity.frame, tracked.identity.size)
        if box is None:
            return False
        if self._difference is None:
            return True

        return _largest_change(self._difference.crop(box)) < MEANINGFUL_CHANGE_LEVELS

    def _lose(self) -> None:
        self._tracked = None
        self._difference = None
        self._has_changed = True


def _tracked_view(view: View) -> _Tracked | None:
    identity = _identity_of(view)
    if identity is None:
        return None

    from PIL import Image

    return _Tracked(identity, Image.frombytes("L", identity.size, view.thumbnail.pixels))


def _identity_of(view: View) -> _Identity | None:
    number = view.number
    if isinstance(number, bool) or not isinstance(number, int) or number <= 0:
        return None

    frame = _valid_box(view.frame)
    if frame is None:
        return None

    thumbnail = view.thumbnail
    if not isinstance(thumbnail, Thumbnail):
        return None

    size = _valid_size(thumbnail.size)
    if size is None or not _is_finite_number(thumbnail.scale) or thumbnail.scale <= 0:
        return None

    if not isinstance(thumbnail.pixels, bytes) or len(thumbnail.pixels) != size[0] * size[1]:
        return None

    return _Identity(number, frame, size)


def _valid_size(size: object) -> tuple[int, int] | None:
    if not isinstance(size, (tuple, list)) or len(size) != 2:
        return None
    if not all(type(side) is int for side in size):
        return None

    width, height = size
    if width <= 0 or height <= 0:
        return None

    return width, height


def _valid_box(values: object) -> Region | None:
    if not isinstance(values, (tuple, list)) or len(values) != 4:
        return None
    if not all(_is_finite_number(value) for value in values):
        return None

    x, y, width, height = (float(value) for value in values)
    if width <= 0 or height <= 0:
        return None
    if not math.isfinite(x + width) or not math.isfinite(y + height):
        return None

    return (x, y, width, height)


def _is_finite_number(value: object) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return abs(value) <= sys.float_info.max

    return isinstance(value, float) and math.isfinite(value)


def _mapped_box(region: object, frame: Region, size: tuple[int, int]) -> PixelBox | None:
    bounds = _valid_box(region)
    if bounds is None:
        return None

    edges: list[tuple[int, int]] = []
    for index in (0, 1):
        origin, length = frame[index], frame[2 + index]
        start = bounds[index] - origin
        end = bounds[index] + bounds[2 + index] - origin
        if start <= 0:
            first = 0
        elif start >= length:
            first = size[index]
        else:
            first = math.floor((start / length) * size[index])

        if end <= 0:
            last = 0
        elif end >= length:
            last = size[index]
        else:
            last = math.ceil((end / length) * size[index])

        if first >= last:
            return None

        edges.append((first, last))

    horizontal, vertical = edges
    return (horizontal[0], vertical[0], horizontal[1], vertical[1])


def _largest_change(image: Image.Image) -> int:
    return int(image.getextrema()[1])
