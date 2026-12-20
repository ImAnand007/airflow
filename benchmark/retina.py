from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

from benchmark import frames, pointwords

SCALE = 2
FONT_PATH = pointwords.FONTS[0][1]
FONT_SIZE_IN_POINTS = 17
MIN_FONT_SIZE_IN_POINTS = 11
MAX_FONT_SIZE_IN_POINTS = 40
LIGHT_CONTRAST = "light"
DARK_CONTRAST = "dark"
CONTRASTS = (LIGHT_CONTRAST, DARK_CONTRAST)
CONTROL_LEFT_IN_POINTS = 180.0
CONTROL_WIDTH_IN_POINTS = 340.0
CONTROL_HEIGHT_IN_POINTS = 60.0
CONTROL_FIRST_TOP_IN_POINTS = 110.0
CONTROL_ROW_STEP_IN_POINTS = 100.0
CORNER_RADIUS_IN_POINTS = 10.0
BORDER_WIDTH_IN_POINTS = 2.0
TEXT_INSET_IN_POINTS = 24.0
CONTROL_LABEL_ROWS = (("Send", "Enviar"), ("Save", "Guardar"), ("Search", "Buscar"), ("Delete", "Eliminar"))
EXPECTED_LABELS = tuple(label for row in CONTROL_LABEL_ROWS for label in row)
Color = tuple[int, int, int]


@dataclass(frozen=True)
class Palette:
    background: Color
    control_fill: Color
    control_outline: Color
    text_color: Color


@dataclass(frozen=True)
class ControlStyle:
    font: ImageFont.FreeTypeFont
    palette: Palette
    top_in_points: float


PALETTES = {
    LIGHT_CONTRAST: Palette((245, 245, 245), (255, 255, 255), (176, 176, 176), (20, 20, 20)),
    DARK_CONTRAST: Palette((32, 32, 32), (44, 44, 44), (96, 96, 96), (238, 238, 238)),
}


@dataclass(frozen=True)
class SyntheticWindow:
    image: object
    bitmap: object
    expected_labels: tuple[str, ...] = EXPECTED_LABELS


def render_window(font_size_in_points: int = FONT_SIZE_IN_POINTS,
                  contrast: str = LIGHT_CONTRAST) -> Image.Image:
    """Draw a deterministic Retina window with generated English and Spanish control names."""
    validate_rendering(font_size_in_points, contrast)
    palette = PALETTES[contrast]
    width = frames.WINDOW_WIDTH_IN_POINTS * SCALE
    height = frames.WINDOW_HEIGHT_IN_POINTS * SCALE
    picture = Image.new("RGB", (width, height), palette.background)
    pen = ImageDraw.Draw(picture)
    font = ImageFont.truetype(FONT_PATH, font_size_in_points * SCALE)

    for index, label in enumerate(EXPECTED_LABELS):
        top_in_points = CONTROL_FIRST_TOP_IN_POINTS + index * CONTROL_ROW_STEP_IN_POINTS
        _draw_control(pen, label, ControlStyle(font, palette, top_in_points))

    return picture


def build_window(font_size_in_points: int = FONT_SIZE_IN_POINTS,
                 contrast: str = LIGHT_CONTRAST) -> SyntheticWindow:
    """Build the synthetic Retina window as an in-memory Core Graphics image."""
    picture = render_window(font_size_in_points, contrast)
    bitmap, image = _memory_image(picture)

    return SyntheticWindow(image=image, bitmap=bitmap, expected_labels=EXPECTED_LABELS)


def validate_rendering(font_size_in_points: int, contrast: str) -> None:
    """Reject a font size outside the supported range or an unknown contrast."""
    if not MIN_FONT_SIZE_IN_POINTS <= font_size_in_points <= MAX_FONT_SIZE_IN_POINTS:
        raise ValueError(f"font_size_in_points must be between "
                         f"{MIN_FONT_SIZE_IN_POINTS} and {MAX_FONT_SIZE_IN_POINTS}")
    if contrast not in PALETTES:
        raise ValueError(f"contrast must be one of {CONTRASTS}")


def _draw_control(pen: ImageDraw.ImageDraw, label: str, style: ControlStyle) -> None:
    left = CONTROL_LEFT_IN_POINTS * SCALE
    top = style.top_in_points * SCALE
    width = CONTROL_WIDTH_IN_POINTS * SCALE
    height = CONTROL_HEIGHT_IN_POINTS * SCALE
    box = [left, top, left + width, top + height]
    pen.rounded_rectangle(box, radius=CORNER_RADIUS_IN_POINTS * SCALE, fill=style.palette.control_fill,
                          outline=style.palette.control_outline,
                          width=round(BORDER_WIDTH_IN_POINTS * SCALE))
    position = (left + TEXT_INSET_IN_POINTS * SCALE, top + height / 2)
    pen.text(position, label, fill=style.palette.text_color, font=style.font, anchor="lm")


def _memory_image(picture: Image.Image) -> tuple[object, object]:
    """Keep the AppKit bitmap alive beside the Core Graphics image it lends its pixels to."""
    import Quartz  # registers the CGImage type before AppKit creates the bitmap

    bitmap = pointwords._bitmap(picture)
    image = bitmap.CGImage()
    bounds = (int(Quartz.CGImageGetWidth(image)), int(Quartz.CGImageGetHeight(image)))
    if bounds != picture.size:
        raise ValueError("the Core Graphics image does not match the synthetic window")

    return bitmap, image


def validate_measurement(window: SyntheticWindow, runs: int, warm_up_runs: int) -> None:
    """Require a labeled window and at least one measured run."""
    if warm_up_runs < 0:
        raise ValueError("warm_up_runs must not be negative")
    if runs < 1:
        raise ValueError("runs must be at least one")
    if not window.expected_labels:
        raise ValueError("expected_labels must not be empty")
