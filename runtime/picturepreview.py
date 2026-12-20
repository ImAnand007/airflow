from __future__ import annotations

from dataclasses import dataclass, field
from math import ceil
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image

THUMBNAIL = (64, 40)
SAMPLE_SCALE = 4
MAX_SAMPLE_SIZE = (960, 540)


@dataclass(frozen=True)
class Preview:
    source: str = field(repr=False)
    original: tuple[int, int]
    size: tuple[int, int]
    extent: tuple[int, int]
    colors: bytes = field(repr=False)
    thumbnail: bytes = field(repr=False)


def grayscale(image: Image.Image) -> bytes:
    """Summarize the full picture for actions without a known destination."""
    from PIL import Image

    return image.convert("L").resize(THUMBNAIL, Image.Resampling.BOX).tobytes()


def prepare(image: Image.Image, encoded: str) -> Preview:
    """Reuse the authorized RGB frame locally before discarding the full image."""
    maximum_width, maximum_height = MAX_SAMPLE_SIZE
    factor = max(SAMPLE_SCALE, ceil(image.width / maximum_width), ceil(image.height / maximum_height))
    reduced = image.reduce(factor)
    # Pillow keeps a partial final block instead of rescaling the entire grid.
    extent = reduced.width * factor, reduced.height * factor
    return Preview(encoded, image.size, reduced.size, extent, reduced.tobytes(), grayscale(reduced))
