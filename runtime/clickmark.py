from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image

    from .actions import Action
    from .picturebudget import PictureContext
    from .pictureencoding import Picture
    from .snapshot import Snapshot

POINT_VERBS = ("press", "open", "menu")
CLICK_HINT = "The ring marks where the last click landed."
RING_RADIUS_IN_PIXELS = 12
RING_HALO_EXTRA_IN_PIXELS = 1
RING_HALO_WIDTH_IN_PIXELS = 5
RING_COLOR_WIDTH_IN_PIXELS = 3
RING_COLOR = (255, 255, 255, 255)
RING_HALO_COLOR = (0, 0, 0, 220)


@dataclass(frozen=True)
class PointClick:
    verb: str
    point: tuple[float, float]


@dataclass(frozen=True)
class PictureGeometry:
    frame: tuple[float, float, float, float]
    window_frame: tuple[float, float, float, float]
    scale: float | None


@dataclass(frozen=True)
class ClickMark:
    context: PictureContext
    geometry: PictureGeometry
    verb: str
    window_point: tuple[float, float]


def for_action(action: Action) -> PointClick | None:
    """Build the click to remember from a successful action, or None when it is not a point click."""
    if action.verb not in POINT_VERBS or action.start is None:
        return None

    return PointClick(action.verb, (float(action.start[0]), float(action.start[1])))


def for_picture(snapshot: Snapshot | None, picture: Picture | None, click: PointClick | None) -> ClickMark | None:
    """Bind a click made on a picture to its exact view and window-relative point."""
    from .picturebudget import take_context

    if (click is None or snapshot is None or click.verb not in POINT_VERBS
            or picture is None or picture.geometry is None):
        return None

    context = take_context(snapshot)
    if context is None:
        return None

    geometry = picture.geometry
    frame, window_frame = geometry.frame, geometry.window_frame
    window_point = (frame[0] - window_frame[0] + click.point[0],
                    frame[1] - window_frame[1] + click.point[1])

    return ClickMark(context, geometry, click.verb, window_point)


def geometry_of(frame: Sequence[float], window_frame: Sequence[float],
                scale: float | None) -> PictureGeometry:
    """Build the geometry a picture is rendered with from its frames and capture scale."""
    shown_x, shown_y, shown_width, shown_height = frame
    window_x, window_y, window_width, window_height = window_frame

    return PictureGeometry(
        (float(shown_x), float(shown_y), float(shown_width), float(shown_height)),
        (float(window_x), float(window_y), float(window_width), float(window_height)),
        scale,
    )


def identity_matches(click: ClickMark, context: PictureContext | None) -> bool:
    """Whether the next read names the same exact process, bundle, window and document."""
    if context is None:
        return False

    before = click.context
    return (before.pid == context.pid and before.bundle_id == context.bundle_id
            and before.window == context.window and before.binding == context.binding)


def same_view(click: ClickMark, geometry: PictureGeometry) -> bool:
    """Whether the next capture keeps the clicked picture's window geometry and scale."""
    return (click.geometry.window_frame == geometry.window_frame
            and click.geometry.scale == geometry.scale)


def mark_spot(click: ClickMark | None, geometry: PictureGeometry,
              size: tuple[int, int]) -> tuple[int, int] | None:
    """Translate a remembered click into the next picture's pixels, or None when it does not match."""
    if click is None or not same_view(click, geometry):
        return None

    x = click.window_point[0] + geometry.window_frame[0] - geometry.frame[0]
    y = click.window_point[1] + geometry.window_frame[1] - geometry.frame[1]
    if not (0 <= x < size[0] and 0 <= y < size[1]):
        return None

    return round(x), round(y)


def draw_ring(part: Image.Image, center: tuple[int, int]) -> None:
    """Draw a small high contrast ring with a transparent center around a picture point."""
    from PIL import ImageDraw

    pen = ImageDraw.Draw(part, "RGBA")
    x, y = center
    radius = RING_RADIUS_IN_PIXELS
    halo = radius + RING_HALO_EXTRA_IN_PIXELS
    pen.ellipse((x - halo, y - halo, x + halo, y + halo), outline=RING_HALO_COLOR,
                width=RING_HALO_WIDTH_IN_PIXELS)
    pen.ellipse((x - radius, y - radius, x + radius, y + radius), outline=RING_COLOR,
                width=RING_COLOR_WIDTH_IN_PIXELS)
