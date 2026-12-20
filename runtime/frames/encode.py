from __future__ import annotations

import hashlib
import io
from typing import TYPE_CHECKING

from .schema import Frame, FramePolicy, Thumbnail

if TYPE_CHECKING:
    from PIL import Image

# The grayscale view both the change gate and the content signature are read from.
DEFAULT_THUMBNAIL_LONGEST_EDGE = 160


def grayscale_thumbnail(image: Image.Image, longest_edge: int, captured_at: float) -> Thumbnail:
    """A small grayscale view of a captured window, its content signature and its moment.

    Args:
        image: The captured window, full resolution.
        longest_edge: The longest edge of the thumbnail in pixels.
        captured_at: When the window was captured, from the monotonic clock.

    Returns:
        The reduced grayscale pixels, their size, the thumbnail to capture width ratio and the
        content signature of the pixels.
    """
    from PIL import Image

    size = fitted_size((image.width, image.height), longest_edge)
    reduced = image.convert("L").resize(size, Image.Resampling.BOX)
    pixels = reduced.tobytes()
    return Thumbnail(pixels, reduced.size, reduced.width / image.width,
                     signature_of(pixels), captured_at)


def fitted_size(size: tuple[int, int], longest_edge: int) -> tuple[int, int]:
    """A size scaled down so its longest edge is at most `longest_edge`, never enlarged."""
    width, height = size
    longest = max(width, height)
    if longest <= longest_edge:
        return width, height

    factor = longest_edge / longest
    return (max(1, round(width * factor)), max(1, round(height * factor)))


def signature_of(pixels: bytes) -> str:
    """The content signature of a thumbnail's pixels."""
    return hashlib.sha256(pixels).hexdigest()


def encode_frame(image: Image.Image, policy: FramePolicy, thumbnail: Thumbnail) -> Frame:
    """Downscale a captured window to the policy's longest edge and encode it as JPEG once.

    Args:
        image: The captured window, full resolution, the same capture the thumbnail is of.
        policy: The longest edge and JPEG quality to encode with.
        thumbnail: The window's thumbnail, carrying the content signature and the moment.

    Returns:
        The JPEG bytes, the picture size, the picture to capture width ratio and the metadata.
    """
    from PIL import Image

    size = fitted_size((image.width, image.height), policy.longest_edge_in_pixels)
    picture = image if size == image.size else image.resize(size, Image.Resampling.LANCZOS)
    return Frame(encode_jpeg(picture, policy.jpeg_quality), picture.width, picture.height,
                 picture.width / image.width, thumbnail.signature, thumbnail.captured_at)


def encode_jpeg(image: Image.Image, quality: int) -> bytes:
    """A Pillow picture as JPEG bytes."""
    encoded = io.BytesIO()
    image.save(encoded, "JPEG", quality=quality)
    return encoded.getvalue()
