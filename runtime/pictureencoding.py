from __future__ import annotations

import base64
import time
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from . import clickmark, clicktrail, ground, picturepreview, pixels, rulers
from .frames.encode import encode_jpeg
from .snapshot import Element

if TYPE_CHECKING:
    from PIL import Image

    from .host.ocrbridge import OcrGraphics
    from .closer.piece import Piece
    from .perception.schema import View

JPEG_QUALITY = 70
BEHIND_A_MENU = ("The attached picture is from before the menu opened: the ring marks the place this menu is of, and none "
                 "of its points can be pressed until the menu closes.")
BEFORE_A_MENU = ("The attached picture is from before the menu opened: none of its points can be pressed until the menu "
                 "closes.")
_NATIVE_SIZE_FAILURES = (AttributeError, ImportError, OSError, RuntimeError, TypeError, ValueError)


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
    observation: View | None = field(default=None, repr=False, compare=False)
    has_trail: bool = field(default=False, repr=False, compare=False)
    is_behind_a_menu: bool = field(default=False, repr=False, compare=False)
    motion_note: str = field(default="", repr=False, compare=False)     # that what it shows moves by itself
    closer: Piece | None = field(default=None, repr=False, compare=False)     # the part asked for, larger
    closer_note: str = field(default="", repr=False, compare=False)     # where it is, or that it could not be shown

    def note(self) -> str:
        """What the planner is told about the picture it is given."""
        if self.is_behind_a_menu:
            return BEHIND_A_MENU if self.is_click_marked else BEFORE_A_MENU

        base = (f"{clicktrail.PICTURE_NOTE} #{self.element_id} as it is now, {self.width} points wide and "
                f"{self.height} high. The red numbers on its top and left edges count points from its top-left corner, "
                f"and a faint line crosses it every 50 points: "
                f"read a place off them and act on it with press #{self.element_id} x y, open #{self.element_id} x y, "
                f"menu #{self.element_id} x y or drag #{self.element_id} x1 y1 x2 y2.")
        hints = (clickmark.CLICK_HINT if self.is_click_marked else "", self.closer_note,
                 self.motion_note, clicktrail.HINT if self.has_trail else "")

        return " ".join((base, *filter(None, hints)))

    def image(self) -> Image.Image | None:
        """The picture as Pillow reads it, or None when it cannot be decoded."""
        from io import BytesIO

        from PIL import Image

        try:
            encoded = base64.b64decode(self.data_url.partition(",")[2], validate=True)
            with Image.open(BytesIO(encoded)) as image:
                return image.convert("RGB")
        except (OSError, ValueError):
            return None


def marked(part: Image.Image) -> Image.Image:
    """A Pillow picture with the numbers and the faint lines a planner reads places off, drawn on it."""
    rulers.draw_rulers(part)
    return part


def render_picture(whole: object, window_frame: list[float], shown: Element, started: float) -> Picture:
    """Render and encode the part of a capture that shows an element."""
    part = marked(part_of_image(whole, window_frame, shown))
    geometry = clickmark.geometry_of(shown.frame, window_frame, capture_scale(whole, window_frame))
    return _encode_picture(part, shown, started, geometry)


def marked_copy(picture: Picture, spot: tuple[int, int] | None, strip: Image.Image | None = None) -> Picture:
    """Encode a planner copy with a ring at a point and a strip under it, leaving the local original as it was."""
    image = picture.image()
    if image is None:
        return picture

    if spot is not None:
        clickmark.draw_ring(image, spot)
    data_url = encode_jpeg_data_url(image if strip is None else with_strip(image, strip))
    preview = replace(picture.preview, source=data_url) if picture.preview is not None else None

    return Picture(data_url, picture.element_id, picture.width, picture.height, picture.ms, preview,
                   picture.geometry, spot is not None, has_trail=strip is not None)


def with_strip(image: Image.Image, strip: Image.Image) -> Image.Image:
    """A picture with a strip of smaller ones under it, which leaves every point of it where it was."""
    from PIL import Image

    joined = Image.new("RGB", (max(image.width, strip.width), image.height + strip.height), clicktrail.BACKGROUND)
    joined.paste(image, (0, 0))
    joined.paste(strip, (0, image.height))

    return joined


def capture_scale(whole: object, window_frame: list[float],
                  graphics: OcrGraphics | None = None) -> float | None:
    """The capture's pixels per point when its pixel dimensions and window size are known, else None."""
    if not ground.is_frame(window_frame):
        return None

    dimensions = _pixel_dimensions(whole, graphics)
    if dimensions is None:
        return None

    width, _ = dimensions
    return width / window_frame[2]


def _pixel_dimensions(whole: object, graphics: OcrGraphics | None) -> tuple[float, float] | None:
    from PIL import Image

    if isinstance(whole, Image.Image):
        return _positive_dimensions(whole.width, whole.height)

    from .host import ocrbridge

    adapter = graphics if graphics is not None else ocrbridge.default_graphics()
    try:
        size = adapter.size(whole)
    except _NATIVE_SIZE_FAILURES:
        return None
    if not isinstance(size, (tuple, list)) or len(size) != 2:
        return None

    return _positive_dimensions(size[0], size[1])


def _positive_dimensions(width: object, height: object) -> tuple[float, float] | None:
    if isinstance(width, bool) or isinstance(height, bool):
        return None
    if not isinstance(width, (int, float)) or not isinstance(height, (int, float)):
        return None
    if not ground.is_point((width, height)) or width <= 0 or height <= 0:
        return None

    return float(width), float(height)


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
                    geometry: clickmark.PictureGeometry | None = None) -> Picture:
    data_url = encode_jpeg_data_url(part)
    preview = picturepreview.prepare(part, data_url)
    elapsed = round((time.perf_counter() - started) * 1e3, 1)
    return Picture(data_url, shown.id, part.width, part.height, elapsed, preview, geometry)
