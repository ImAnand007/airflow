from __future__ import annotations

import base64
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from . import clickmark, picturepreview, pixels, rulers
from .frames.encode import encode_jpeg
from .snapshot import Element

if TYPE_CHECKING:
    from PIL import Image

JPEG_QUALITY = 70
ClickPreparer = Callable[[object, list[float], Element, float], "Picture"]


@dataclass(frozen=True)
class PictureFrame:
    whole: object
    window_frame: list[float]
    shown: Element
    started: float


@dataclass(frozen=True)
class Picture:
    data_url: str
    element_id: int      # the element whose top-left corner the picture's points are counted from
    width: int
    height: int
    ms: float
    preview: picturepreview.Preview | None = field(default=None, repr=False, compare=False)
    geometry: clickmark.PictureGeometry | None = field(default=None, repr=False, compare=False)
    is_click_marked: bool = field(default=False, repr=False, compare=False)

    def note(self) -> str:
        """What the planner is told about the picture it is given."""
        base = (f"The attached picture shows element #{self.element_id} as it is now, {self.width} points wide and "
                f"{self.height} high. The red numbers on its top and left edges count points from its top-left corner, "
                f"and a faint line crosses it every 50 points: "
                f"read a place off them and act on it with press #{self.element_id} x y, open #{self.element_id} x y, "
                f"menu #{self.element_id} x y or drag #{self.element_id} x1 y1 x2 y2.")
        if self.is_click_marked:
            return f"{base} {clickmark.CLICK_HINT}"

        return base


def marked(part: Image.Image) -> Image.Image:
    """A Pillow picture with the numbers and the faint lines a planner reads places off, drawn on it."""
    rulers.draw_rulers(part)
    return part


def render_picture(whole: object, window_frame: list[float], shown: Element, started: float,
                   click: clickmark.ClickMark | None = None) -> Picture:
    """Render and encode the part of a capture that shows an element."""
    part = marked(part_of_image(whole, window_frame, shown))
    geometry = clickmark.geometry_of(shown.frame, window_frame, capture_scale(whole, window_frame))
    spot = clickmark.mark_spot(click, geometry, part.size)
    return _encode_picture(part, shown, started, spot, geometry)


def render_with(prepare: ClickPreparer, frame: PictureFrame, click: clickmark.ClickMark | None) -> Picture:
    """Render through an injected preparer, passing a click only to the real renderer."""
    if click is not None and prepare is render_picture:
        return render_picture(frame.whole, frame.window_frame, frame.shown, frame.started, click)

    return prepare(frame.whole, frame.window_frame, frame.shown, frame.started)


def capture_scale(whole: object, window_frame: list[float]) -> float | None:
    """The capture's pixels per point when its width is known, else None."""
    width = getattr(whole, "width", None)
    if not isinstance(width, (int, float)) or width <= 0 or len(window_frame) < 3 or window_frame[2] <= 0:
        return None

    return width / window_frame[2]


def part_of_image(whole: object, window_frame: list[float], shown: Element) -> Image.Image:
    """The part of a capture that shows an element, as an RGB Pillow picture."""
    from PIL import Image

    if isinstance(whole, Image.Image):
        return part_of_pillow_image(whole, window_frame, shown)

    part = pixels.as_rgb_image(pixels.crop_in_points(whole, window_frame, shown.frame))
    return part if part.mode == "RGB" else part.convert("RGB")


def part_of_pillow_image(whole: Image.Image, window_frame: list[float], shown: Element) -> Image.Image:
    """The part of a Pillow capture that shows an element, scaled to one pixel a point."""
    from PIL import Image

    scale = whole.width / window_frame[2]
    x, y, width, height = shown.frame
    left, top = (x - window_frame[0]) * scale, (y - window_frame[1]) * scale
    crop_box = (round(left), round(top), round(left + width * scale), round(top + height * scale))
    size = (round(width), round(height))
    if getattr(whole, "height", None) is not None and crop_box == (0, 0, whole.width, whole.height):
        part = whole.resize(size, Image.LANCZOS, box=crop_box)
    else:
        part = whole.crop(crop_box).resize(size, Image.LANCZOS)
    return part if part.mode == "RGB" else part.convert("RGB")


def encode_jpeg_data_url(part: Image.Image) -> str:
    """Encode a Pillow picture as a JPEG data URL."""
    return "data:image/jpeg;base64," + base64.b64encode(encode_jpeg(part, JPEG_QUALITY)).decode()


def _encode_picture(part: Image.Image, shown: Element, started: float,
                    spot: tuple[int, int] | None = None,
                    geometry: clickmark.PictureGeometry | None = None) -> Picture:
    if spot is None:
        data_url = encode_jpeg_data_url(part)
        preview = picturepreview.prepare(part, data_url)
        elapsed = round((time.perf_counter() - started) * 1e3, 1)
        return Picture(data_url, shown.id, part.width, part.height, elapsed, preview, geometry)

    drawn = part.copy()
    clickmark.draw_ring(drawn, spot)
    data_url = encode_jpeg_data_url(drawn)
    preview = picturepreview.prepare(part, data_url)
    elapsed = round((time.perf_counter() - started) * 1e3, 1)
    return Picture(data_url, shown.id, part.width, part.height, elapsed, preview, geometry, True)
