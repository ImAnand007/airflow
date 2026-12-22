from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import ground
from .binding import is_same_title

if TYPE_CHECKING:
    from PIL import Image

    from .actions import Action
    from .picturebudget import PictureContext
    from .pictureencoding import Picture
    from .snapshot import Snapshot

POINT_VERBS = ("press", "open", "menu")
REVEALING_KINDS = frozenset({"button", "cell", "image", "link", "row"})     # a press may show what they hide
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
    target: int | None = None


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
    before: Picture | None = None     # for a control pressed by its name: the picture it was pressed on
    asked_on: Picture | None = None   # for a menu: the picture its place was named on, all there is to see while it is open


def for_action(action: Action) -> PointClick | None:
    """Build the click to remember from a successful action, or None when it is not a point click."""
    if action.verb not in POINT_VERBS or action.start is None:
        return None
    if not _is_element_id(action.target) or not ground.is_point(action.start):
        return None

    return PointClick(action.verb, (float(action.start[0]), float(action.start[1])), action.target)


def for_picture(snapshot: Snapshot | None, picture: Picture | None,
                click: PointClick | None) -> ClickMark | None:
    """Bind a click made on a picture to its exact view and window-relative point."""
    from .picturebudget import take_context

    if click is None or snapshot is None or picture is None:
        return None
    if click.verb not in POINT_VERBS or picture.geometry is None:
        return None
    if not ground.is_point(click.point) or not _has_known_geometry(picture.geometry):
        return None
    if not _is_pictured(snapshot, picture, click.target):
        return None

    context = take_context(snapshot)
    if context is None:
        return None

    geometry = picture.geometry
    frame, window_frame = geometry.frame, geometry.window_frame
    window_point = (frame[0] - window_frame[0] + click.point[0],
                    frame[1] - window_frame[1] + click.point[1])
    if not ground.is_point(window_point):
        return None

    return ClickMark(context, geometry, click.verb, window_point, asked_on=picture if click.verb == "menu" else None)


def for_control(snapshot: Snapshot | None, picture: Picture | None, action: Action | None) -> ClickMark | None:
    """The place of a control pressed by its name, with the picture of it from before the press."""
    from .picturebudget import take_context

    if action is None or action.verb != "press" or action.start is not None or picture is None or snapshot is None:
        return None
    element, geometry, context = snapshot.get(action.target), picture.geometry, take_context(snapshot)
    if element is None or element.kind not in REVEALING_KINDS or not ground.is_frame(element.frame):
        return None
    if context is None or not _has_known_geometry(geometry):
        return None

    left, top, width, height = element.frame
    window_point = left + width / 2 - geometry.window_frame[0], top + height / 2 - geometry.window_frame[1]

    return ClickMark(context, geometry, action.verb, window_point, picture)


def _is_pictured(snapshot: Snapshot, picture: Picture, target: int | None) -> bool:
    """Whether a click names what the picture shows, which a read made since may number another way."""
    if not _is_element_id(target):
        return False

    element = snapshot.get(target)
    is_same_place = element is not None and tuple(element.frame or ()) == picture.geometry.frame

    return target == picture.element_id or is_same_place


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
            and is_same_title(before, context) and before.binding == context.binding)


def same_view(click: ClickMark, geometry: PictureGeometry) -> bool:
    """Whether the next capture keeps the clicked picture's window geometry and scale."""
    if not _has_known_geometry(click.geometry) or not _has_known_geometry(geometry):
        return False

    return (click.geometry.window_frame == geometry.window_frame
            and click.geometry.scale == geometry.scale)


def mark_spot(click: ClickMark | None, geometry: PictureGeometry,
              size: tuple[int, int]) -> tuple[int, int] | None:
    """Translate a remembered click into the next picture's pixels, or None when it does not match."""
    if click is None or not _is_picture_size(size) or not ground.is_point(click.window_point):
        return None
    if not same_view(click, geometry):
        return None

    x = click.window_point[0] + geometry.window_frame[0] - geometry.frame[0]
    y = click.window_point[1] + geometry.window_frame[1] - geometry.frame[1]
    if not (0 <= x < size[0] and 0 <= y < size[1]):
        return None

    spot = round(x), round(y)
    return spot if spot[0] < size[0] and spot[1] < size[1] else None


def spot_in(click: ClickMark | None, context: PictureContext | None, picture: Picture) -> tuple[int, int] | None:
    """Where a click falls in a picture of the same window and document, or None in any other."""
    if click is None or picture.geometry is None or not identity_matches(click, context):
        return None

    return mark_spot(click, picture.geometry, (picture.width, picture.height))


def _is_element_id(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _is_picture_size(size: object) -> bool:
    if not isinstance(size, (list, tuple)) or len(size) != 2:
        return False

    return all(isinstance(value, int) and not isinstance(value, bool) and value > 0 for value in size)


def _has_known_geometry(geometry: PictureGeometry | None) -> bool:
    if geometry is None or geometry.scale is None or not ground.is_finite(geometry.scale):
        return False
    if geometry.scale <= 0:
        return False

    return ground.is_frame(geometry.frame) and ground.is_frame(geometry.window_frame)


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
