from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PIL import ImageDraw, ImageFont

Color = tuple[int, int, int]
Box = tuple[int, int, int, int]
Font = ImageFont.FreeTypeFont | ImageFont.ImageFont
FontLoader = Callable[..., Font]
DEFAULT_FONT_SIZE = 12
BUTTON_RADIUS = 4


@dataclass(frozen=True)
class Button:
    box: Box
    text: str
    fill: Color
    ink: Color


@dataclass(frozen=True)
class Caption:
    position: tuple[int, int]
    text: str
    fill: Color


def load_font(font_loader: FontLoader = ImageFont.load_default, size: int = DEFAULT_FONT_SIZE) -> Font:
    """Load the default font, falling back to an unsized load on Pillow 10.0."""
    try:
        return font_loader(size=size)
    except TypeError:
        return font_loader()


def draw_button(pen: ImageDraw.ImageDraw, button: Button, font: Font) -> None:
    """Draw a rounded filled button with centered text."""
    pen.rounded_rectangle(button.box, radius=BUTTON_RADIUS, fill=button.fill, outline=button.fill)
    center = ((button.box[0] + button.box[2]) / 2, (button.box[1] + button.box[3]) / 2)
    pen.text(center, button.text, fill=button.ink, font=font, anchor="mm")


def draw_caption(pen: ImageDraw.ImageDraw, caption: Caption, font: Font) -> None:
    """Draw left-aligned text at a pixel position."""
    pen.text(caption.position, caption.text, fill=caption.fill, font=font)
