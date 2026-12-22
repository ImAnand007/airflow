from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .. import ground, picturebudget, pointerimage
from ..lookidentity import Gate, holds
from ..picturebudget import PictureContext
from .schema import Region, View

if TYPE_CHECKING:
    from ..picturescreen import Captured, PictureScreen
    from .watch import Pacing, Watch

THUMBNAIL_LONGEST_EDGE_IN_PIXELS = 320


@dataclass(frozen=True)
class Source:
    context: PictureContext
    initial: View
    seen: Callable[[Captured, View], None] | None = None     # told of every view the watch takes


def view_of(captured: Captured) -> View | None:
    """A local view of a verified capture, or None when its identity or pixels are unusable.

    Args:
        captured: Window capture whose number, point frame and pixels were checked by the screen.

    Returns:
        A view holding an immutable frame copy and a small grayscale thumbnail, or None.
    """
    number = _window_number(captured.number)
    frame = _points(captured.frame)
    if number is None or frame is None:
        return None

    try:
        picture = picture_of(captured, frame)
        if picture is None:
            return None

        from ..frames.encode import grayscale_thumbnail

        thumbnail = grayscale_thumbnail(picture, THUMBNAIL_LONGEST_EDGE_IN_PIXELS, time.monotonic())
    except Exception:  # A failed conversion is no observation and must never break the watch.
        return None

    return View(number, frame, thumbnail)


def read_view(screen: PictureScreen, context: PictureContext,
              seen: Callable[[Captured, View], None] | None = None) -> View | None:
    """Capture one view bound to the context while consent and strict identity still hold.

    Args:
        screen: The injected screen that checks consent and captures the window.
        context: The original process, window and document identity to capture.
        seen: Told of a view that passed every check, with the capture it was made from.

    Returns:
        The observed view, or None when consent stops, strict identity changed or capture failed.
    """
    if not screen.is_enabled():
        return None

    if picturebudget.strict() and not holds(context, Gate(screen, is_closed=False)):
        return None

    captured = _capture(screen, context)
    if captured is None:
        return None

    view = _view(captured)
    if view is None or not screen.is_enabled():
        return None

    if picturebudget.strict() and not _strictly_acceptable(screen, context, captured):
        return None
    if seen is not None:
        seen(captured, view)

    return view


def _capture(screen: PictureScreen, context: PictureContext) -> Captured | None:
    try:
        captured = screen.capture(context)
    except Exception:  # A failed capture is no observation and must never break the watch.
        return None

    if captured is None or not screen.is_enabled():
        return None

    return captured


def _view(captured: Captured) -> View | None:
    try:
        return view_of(captured)
    except Exception:  # A malformed view is no observation and must never break the watch.
        return None


def _strictly_acceptable(screen: PictureScreen, context: PictureContext, captured: Captured) -> bool:
    if not screen.is_safe_text(captured):
        return False

    return holds(context, Gate(screen, is_closed=False))


def start_watch(
    screen: PictureScreen,
    source: Source,
    stopped: Callable[[], bool],
    on_visual_change: Callable[[], None] | None = None,
    pacing: Pacing | None = None,
) -> Watch:
    """Start observing the bound source window until consent or stop ends the watch.

    Args:
        screen: The injected screen used for consent, identity and capture.
        source: The original capture identity and the initial view of the watch.
        stopped: Asked before and after each observation; True ends observation.
        on_visual_change: Told once, when something is drawn.
        pacing: How often it looks, as every turn does when left out.

    Returns:
        The running watch, which owns the final synchronous capture when closed.
    """
    from .watch import Pacing, Watch

    context = source.context

    def capture_view() -> View | None:
        if stopped():
            return None

        view = read_view(screen, context, source.seen)
        if view is None or stopped():
            return None

        return view

    watch = Watch(source.initial, capture_view, stopped, pacing or Pacing(), on_visual_change=on_visual_change)
    watch.start()
    return watch


def _window_number(number: object) -> int | None:
    if isinstance(number, bool) or not isinstance(number, int) or number <= 0:
        return None

    return number


def _points(frame: object) -> Region | None:
    if not ground.is_frame(frame):
        return None

    return (float(frame[0]), float(frame[1]), float(frame[2]), float(frame[3]))


def picture_of(captured: Captured, frame: Region) -> object | None:
    """The small picture of a capture, at most one pixel a point, or None when it cannot be drawn."""
    points = pointerimage.target_size(frame)
    picture = _fitted_picture(captured, frame, points)
    if picture is not None:
        return picture

    return _point_picture(captured, frame, points)


def _fitted_picture(captured: Captured, frame: Region, points: tuple[int, int]) -> object | None:
    size = pointerimage.fitted_size(points, THUMBNAIL_LONGEST_EDGE_IN_PIXELS)
    picture = captured.pixels.pointer_fitted_picture(captured.image, list(frame), size)
    if not _has_size(picture, size):
        return None

    return picture


def _point_picture(captured: Captured, frame: Region, points: tuple[int, int]) -> object | None:
    picture = captured.pixels.pointer_picture(captured.image, list(frame), points)
    if not _has_size(picture, points):
        return None

    return picture


def _has_size(picture: object, size: tuple[int, int]) -> bool:
    picture_size = getattr(picture, "size", None)
    if not isinstance(picture_size, (tuple, list)) or len(picture_size) != 2:
        return False
    if not all(type(side) is int and side > 0 for side in picture_size):
        return False

    return tuple(picture_size) == size
