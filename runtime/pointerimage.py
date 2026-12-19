from __future__ import annotations

from typing import Protocol

from . import ground, host

Size = tuple[int, int]


class PictureConverter(Protocol):
    def __call__(self, image: object, frame: ground.Frame, size: Size) -> object | None:
        """Return a window image as a picture at one pixel a point."""
        ...


class FittedPictureConverter(Protocol):
    def __call__(self, image: object, frame: ground.Frame, size: Size) -> object | None:
        """Return the whole window drawn directly at its final fitted size."""
        ...


def target_size(frame: ground.Frame) -> Size:
    """The window size in points, floored and at least one pixel per side."""
    return max(1, int(frame[2])), max(1, int(frame[3]))


def fitted_size(size: Size, side: int) -> Size:
    """The picture size after fitting its longest side to `side`, proportions kept."""
    width, height = size
    longest = max(width, height)
    if longest <= side:
        return width, height

    scale = side / longest
    return max(1, round(width * scale)), max(1, round(height * scale))


def graphics_picture(image: object, frame: ground.Frame, size: Size) -> object | None:
    """Crop and scale a window image to points through the current host."""
    try:
        return host.current().pixels.pointer_picture(image, list(frame), size)
    except (AttributeError, ImportError, NotImplementedError, OSError, RuntimeError, TypeError, ValueError):
        return None


def graphics_fitted_picture(image: object, frame: ground.Frame, size: Size) -> object | None:
    """Draw the whole window at its final size through the current host."""
    try:
        return host.current().pixels.pointer_fitted_picture(image, list(frame), size)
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


def at_fitted_points(image: object, frame: object, side: int,
                     convert: PictureConverter = graphics_picture,
                     direct: FittedPictureConverter = graphics_fitted_picture) -> object | None:
    """The window as the pointer model sees it, drawn once at its final fitted size when exact.

    A picture already in memory, a fractional point frame or a backing size that does not match
    falls back to the point-sized path.
    """
    if image is None or not ground.is_frame(frame):
        return None

    if hasattr(image, "size"):
        return at_points(image, frame, convert=convert)

    size = fitted_size(target_size(frame), side)
    if _is_whole_point_frame(frame):
        picture = direct(image, frame, size)
        if _has_exact_size(picture, size):
            return picture

    return at_points(image, frame, convert=convert)


def fit_to_side(picture: object, side: int) -> object:
    """The picture with its longest side at most `side`, proportions kept; a smaller one as it is."""
    width, height = picture.size
    longest = max(width, height)
    if longest <= side:
        return picture

    return picture.resize(fitted_size((width, height), side))


def _has_valid_size(picture: object) -> bool:
    if picture is None:
        return False
    size = getattr(picture, "size", None)

    return (isinstance(size, (tuple, list)) and len(size) == 2
            and all(isinstance(value, int) and not isinstance(value, bool) and value > 0 for value in size))


def _has_exact_size(picture: object, size: Size) -> bool:
    if not _has_valid_size(picture):
        return False

    return tuple(picture.size) == size


def _is_whole_point_frame(frame: ground.Frame) -> bool:
    return frame[2] == int(frame[2]) and frame[3] == int(frame[3])


def _fitted_to(picture: object, size: Size) -> object | None:
    if tuple(picture.size) == size or not hasattr(picture, "resize"):
        return picture

    resized = picture.resize(size)
    if not _has_valid_size(resized):
        return None

    return resized
