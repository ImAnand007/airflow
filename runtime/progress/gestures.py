from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..actions import Action
from ..pictureencoding import Picture
from ..picturepreview import MAX_SAMPLE_SIZE, SAMPLE_SCALE
from ..snapshot import Snapshot
from ..surface import SURFACE_KIND

if TYPE_CHECKING:
    from PIL import Image

RADIUS_POINTS = 32
CHANNEL_CHANGE = 28
CHANNELS = 3


@dataclass(frozen=True)
class Surface:
    identifier: int
    handle: object = field(repr=False)
    document: object = field(repr=False)
    frame: tuple[float, ...]
    size: tuple[int, int]

    def destination(self, action: Action) -> tuple[int, int] | None:
        """Locate an explicit click or drop in the picture used to choose the action."""
        if not action.start or action.target != self.identifier:
            return None

        return action.end if action.verb == "drag" else action.start

    def matches(self, other: Surface) -> bool:
        """Require the same surface and coordinate system despite transient ID changes."""
        return (self.handle == other.handle and self.document == other.document
                and self.frame == other.frame and self.size == other.size)


def surface(snapshot: Snapshot, picture: Picture) -> Surface | None:
    """Bind a sample to the exact pictured canvas or window."""
    element = snapshot.get(picture.element_id)
    if not element or element.kind != SURFACE_KIND or not element.frame or element.offscreen or element.secure:
        return None

    size = picture.width, picture.height
    if min(size) <= 0 or tuple(round(value) for value in element.frame[2:]) != size:
        return None

    binding = snapshot.binding
    document = (binding.page, hash(binding.url)) if binding else None
    return Surface(element.id, element.handle, document, tuple(element.frame), size)


@dataclass(frozen=True)
class Sample:
    surface: Surface
    size: tuple[int, int]
    pixels: bytes = field(repr=False)

    def changed(self, after: Sample, point: tuple[int, int]) -> bool:
        """Look for a two-dimensional cluster of changed color samples near a gesture."""
        if self.size != after.size or not self.surface.matches(after.surface):
            return False

        width, height = self.size
        across, down = self.surface.size
        columns = _bounds(point[0], across, width)
        rows = _bounds(point[1], down, height)
        previous: set[int] = set()
        for row in rows:
            changed = {column for column in columns
                       if self._changed_pixel(after, (row * width + column) * CHANNELS)}
            overlap = previous & changed
            if any(column + 1 in overlap for column in overlap):
                return True

            previous = changed

        return False

    def _changed_pixel(self, after: Sample, index: int) -> bool:
        return any(abs(self.pixels[channel] - after.pixels[channel]) > CHANNEL_CHANGE
                   for channel in range(index, index + CHANNELS))


def _bounds(position: int, points: int, samples: int) -> range:
    if not 0 <= position <= points:
        return range(0)

    start = (position - RADIUS_POINTS) * samples // points
    end = (position + RADIUS_POINTS) * samples // points
    return range(max(0, start), min(samples, end + 1))


def sample(image: Image.Image, shown: Surface) -> Sample:
    """Reduce an already permitted picture for the next local observation only."""
    from PIL import Image

    width, height = shown.size
    target = tuple(max(1, min(limit, side // SAMPLE_SCALE)) for limit, side in zip(MAX_SAMPLE_SIZE, (width, height)))
    image.draft("RGB", target)
    if image.size != target:
        image = image.resize(target, Image.Resampling.BOX)
    if image.mode != "RGB":
        image = image.convert("RGB")

    return Sample(shown, image.size, image.tobytes())
