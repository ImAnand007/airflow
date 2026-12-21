from __future__ import annotations

from typing import TYPE_CHECKING

from ..host.levels import Label
from .schema import PixelBox

if TYPE_CHECKING:
    from PIL import Image

TILE_SIZE_PIXELS = 32
CROP_PADDING_PIXELS = 24
MAX_CHANGED_FRACTION = 0.35
BOUNDARY_TOLERANCE = 1e-9
NormalizedBox = tuple[float, float, float, float]


def _tile_box_for_pixels(pixel_box: PixelBox, size: tuple[int, int]) -> PixelBox:
    left, top, right, bottom = pixel_box
    width, height = size
    tile = TILE_SIZE_PIXELS
    tile_left = left // tile * tile
    tile_top = top // tile * tile
    tile_right = min((right + tile - 1) // tile * tile, width)
    tile_bottom = min((bottom + tile - 1) // tile * tile, height)

    return (tile_left, tile_top, tile_right, tile_bottom)


def changed_tiles(previous: Image.Image, current: Image.Image) -> PixelBox | None:
    """Bounding box of tiles whose exact RGB bytes differ, or None when the images are equal."""
    from PIL import ImageChops

    width, height = current.size
    if previous.size != current.size:
        return (0, 0, width, height)

    pixel_box = ImageChops.difference(previous, current).getbbox()
    if pixel_box is None:
        return None

    return _tile_box_for_pixels(pixel_box, current.size)


def is_localized(changed: PixelBox, size: tuple[int, int]) -> bool:
    """Whether the changed box covers a small enough fraction for a partial re-read."""
    width, height = size
    changed_area = (changed[2] - changed[0]) * (changed[3] - changed[1])

    return changed_area / (width * height) <= MAX_CHANGED_FRACTION


def padded_crop_box(changed: PixelBox, size: tuple[int, int]) -> PixelBox:
    """Expand a changed pixel box by padding and clip it to the image."""
    width, height = size
    left = max(0, changed[0] - CROP_PADDING_PIXELS)
    top = max(0, changed[1] - CROP_PADDING_PIXELS)
    right = min(width, changed[2] + CROP_PADDING_PIXELS)
    bottom = min(height, changed[3] + CROP_PADDING_PIXELS)

    return (left, top, right, bottom)


def normalized_box(box: PixelBox, size: tuple[int, int]) -> NormalizedBox:
    """Convert a pixel box into a normalized label box."""
    width, height = size
    left, top, right, bottom = box

    return (left / width, top / height, (right - left) / width, (bottom - top) / height)


def boxes_intersect(first: NormalizedBox | list[float], second: NormalizedBox) -> bool:
    """Whether two normalized boxes overlap."""
    return (first[0] < second[0] + second[2] and second[0] < first[0] + first[2]
            and first[1] < second[1] + second[3] and second[1] < first[1] + first[3])


def is_inside(box: NormalizedBox | list[float], container: NormalizedBox) -> bool:
    """Whether a normalized box lies fully inside another, allowing float rounding."""
    tolerance = BOUNDARY_TOLERANCE

    return (box[0] >= container[0] - tolerance and box[1] >= container[1] - tolerance
            and box[0] + box[2] <= container[0] + container[2] + tolerance
            and box[1] + box[3] <= container[1] + container[3] + tolerance)


def map_crop_label(label: Label, crop: PixelBox, size: tuple[int, int]) -> Label:
    """Map a crop-local normalized label into full-image normalized coordinates."""
    text, (x, y, width, height) = label
    left, top, right, bottom = crop
    crop_width = right - left
    crop_height = bottom - top
    full_width, full_height = size
    mapped = [
        (left + x * crop_width) / full_width,
        (top + y * crop_height) / full_height,
        width * crop_width / full_width,
        height * crop_height / full_height,
    ]

    return text, mapped


def touches_interior_crop_edge(box: NormalizedBox | list[float], crop: PixelBox,
                               crop_norm: NormalizedBox, size: tuple[int, int]) -> bool:
    """Whether a crop label touches a crop edge that is not an image edge."""
    tolerance = BOUNDARY_TOLERANCE
    full_width, full_height = size

    if crop[0] > 0 and box[0] <= crop_norm[0] + tolerance:
        return True
    if crop[1] > 0 and box[1] <= crop_norm[1] + tolerance:
        return True
    if crop[2] < full_width and box[0] + box[2] >= crop_norm[0] + crop_norm[2] - tolerance:
        return True
    if crop[3] < full_height and box[1] + box[3] >= crop_norm[1] + crop_norm[3] - tolerance:
        return True

    return False
