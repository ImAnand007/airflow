from __future__ import annotations

from typing import TypeGuard

from ..frames.schema import Thumbnail
from ..ground import is_finite, is_frame
from .schema import View


def is_valid_view(view: object) -> TypeGuard[View]:
    """Whether a view has a number, a frame and a complete thumbnail."""
    if not isinstance(view, View):
        return False
    if isinstance(view.number, bool) or not isinstance(view.number, int) or view.number <= 0:
        return False
    if not is_frame(view.frame):
        return False

    return _is_valid_thumbnail(view.thumbnail)


def _is_valid_thumbnail(thumbnail: object) -> bool:
    if not isinstance(thumbnail, Thumbnail):
        return False

    size = thumbnail.size
    if not isinstance(size, (tuple, list)) or len(size) != 2:
        return False

    width, height = size
    if type(width) is not int or type(height) is not int or width <= 0 or height <= 0:
        return False
    if not is_finite(thumbnail.scale) or thumbnail.scale <= 0:
        return False

    return isinstance(thumbnail.pixels, bytes) and len(thumbnail.pixels) == width * height
