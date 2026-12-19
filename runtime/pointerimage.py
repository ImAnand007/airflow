from __future__ import annotations

from typing import Protocol

from . import ground, host

Size = tuple[int, int]


class PictureConverter(Protocol):
    def __call__(self, image: object, frame: ground.Frame, size: Size) -> object | None:
        """Return a window image as a picture at one pixel a point."""
        ...


def target_size(frame: ground.Frame) -> Size:
    """The window size in points, floored and at least one pixel per side."""
    return max(1, int(frame[2])), max(1, int(frame[3]))


def graphics_picture(image: object, frame: ground.Frame, size: Size) -> object | None:
    """Crop and scale a window image to points through the current host."""
    try:
        return host.current().pixels.pointer_picture(image, list(frame), size)
    except (AttributeError, ImportError, NotImplementedError, OSError, RuntimeError, TypeError, ValueError):
        return None


def at_points(image: object, frame: object, convert: PictureConverter = graphics_picture) -> object | None:
    """The window as the pointer model sees it, at one pixel a point.

    The model sees the window in points rather than Retina pixels: on a Retina screen the full
    picture took 8 s and the model was right on 4 of 12 real toolbar buttons; at point size,
    1.7 s and 8 of 12 (browser toolbar, both languages). A picture already in memory keeps its
    pixels and is resized only when its size differs from the window's size in points.
    """
    if image is None or not ground.is_frame(frame):
        return None

    size = target_size(frame)
    picture = image if hasattr(image, "size") else convert(image, frame, size)
    if not _has_valid_size(picture):
        return None

    return _fitted_to(picture, size)


def fit_to_side(picture: object, side: int) -> object:
    """The picture with its longest side at most `side`, proportions kept; a smaller one as it is."""
    width, height = picture.size
    longest = max(width, height)
    if longest <= side:
        return picture

    scale = side / longest
    return picture.resize((max(1, round(width * scale)), max(1, round(height * scale))))


def _has_valid_size(picture: object) -> bool:
    if picture is None:
        return False
    size = getattr(picture, "size", None)

    return (isinstance(size, (tuple, list)) and len(size) == 2
            and all(isinstance(value, int) and not isinstance(value, bool) and value > 0 for value in size))


def _fitted_to(picture: object, size: Size) -> object | None:
    if tuple(picture.size) == size or not hasattr(picture, "resize"):
        return picture

    resized = picture.resize(size)
    if not _has_valid_size(resized):
        return None

    return resized
