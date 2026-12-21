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
BYTES_PER_RGB_PIXEL = 3
NormalizedBox = tuple[float, float, float, float]


def _rows_differ(previous: bytes, current: bytes, stride: int, tile: PixelBox) -> bool:
    left, top, right, bottom = tile
    start_column = left * BYTES_PER_RGB_PIXEL
    end_column = right * BYTES_PER_RGB_PIXEL
    for row in range(top, bottom):
        start = row * stride + start_column
        end = row * stride + end_column
        if previous[start:end] != current[start:end]:
            return True

    return False


def changed_tiles(previous: Image.Image, current: Image.Image) -> PixelBox | None:
    """Bounding box of tiles whose exact RGB bytes differ, or None when the images are equal."""
    width, height = current.size
    if previous.size != current.size:
        return (0, 0, width, height)

    previous_bytes = previous.tobytes()
    current_bytes = current.tobytes()
    if previous_bytes == current_bytes:
        return None

    changed_left, changed_top = width, height
    changed_right = changed_bottom = 0
    stride = width * BYTES_PER_RGB_PIXEL
    for top in range(0, height, TILE_SIZE_PIXELS):
        bottom = min(top + TILE_SIZE_PIXELS, height)
        for left in range(0, width, TILE_SIZE_PIXELS):
            right = min(left + TILE_SIZE_PIXELS, width)
            if not _rows_differ(previous_bytes, current_bytes, stride, (left, top, right, bottom)):
                continue

            changed_left = min(changed_left, left)
            changed_top = min(changed_top, top)
            changed_right = max(changed_right, right)
            changed_bottom = max(changed_bottom, bottom)

    if changed_right == 0:
        return None

    return (changed_left, changed_top, changed_right, changed_bottom)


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
