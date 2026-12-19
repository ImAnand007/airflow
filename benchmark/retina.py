from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

from benchmark import frames, pointwords

SCALE = 2
FONT_PATH = pointwords.FONTS[0][1]
FONT_SIZE_IN_POINTS = 17
BACKGROUND = (245, 245, 245)
CONTROL_FILL = (255, 255, 255)
CONTROL_OUTLINE = (176, 176, 176)
TEXT_COLOR = (20, 20, 20)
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


@dataclass(frozen=True)
class SyntheticWindow:
    image: object
    bitmap: object
    expected_labels: tuple[str, ...] = EXPECTED_LABELS


def render_window() -> Image.Image:
    """Draw a deterministic Retina window with generated English and Spanish control names."""
    width = frames.WINDOW_WIDTH_IN_POINTS * SCALE
    height = frames.WINDOW_HEIGHT_IN_POINTS * SCALE
    picture = Image.new("RGB", (width, height), BACKGROUND)
    pen = ImageDraw.Draw(picture)
    font = ImageFont.truetype(FONT_PATH, FONT_SIZE_IN_POINTS * SCALE)

    for index, label in enumerate(EXPECTED_LABELS):
        _draw_control(pen, label, font, index)

    return picture


def build_window() -> SyntheticWindow:
    """Build the synthetic Retina window as an in-memory Core Graphics image."""
    picture = render_window()
    bitmap, image = _memory_image(picture)

    return SyntheticWindow(image=image, bitmap=bitmap, expected_labels=EXPECTED_LABELS)


def _draw_control(pen: ImageDraw.ImageDraw, label: str, font: ImageFont.FreeTypeFont, index: int) -> None:
    left = CONTROL_LEFT_IN_POINTS * SCALE
    top = (CONTROL_FIRST_TOP_IN_POINTS + index * CONTROL_ROW_STEP_IN_POINTS) * SCALE
    width = CONTROL_WIDTH_IN_POINTS * SCALE
    height = CONTROL_HEIGHT_IN_POINTS * SCALE
    box = [left, top, left + width, top + height]
    pen.rounded_rectangle(box, radius=CORNER_RADIUS_IN_POINTS * SCALE, fill=CONTROL_FILL,
                          outline=CONTROL_OUTLINE, width=round(BORDER_WIDTH_IN_POINTS * SCALE))
    position = (left + TEXT_INSET_IN_POINTS * SCALE, top + height / 2)
    pen.text(position, label, fill=TEXT_COLOR, font=font, anchor="lm")


def _memory_image(picture: Image.Image) -> tuple[object, object]:
    """Keep the AppKit bitmap alive beside the Core Graphics image it lends its pixels to."""
    import Quartz  # registers the CGImage type before AppKit creates the bitmap

    bitmap = pointwords._bitmap(picture)
    image = bitmap.CGImage()
    bounds = (int(Quartz.CGImageGetWidth(image)), int(Quartz.CGImageGetHeight(image)))
    if bounds != picture.size:
        raise ValueError("the Core Graphics image does not match the synthetic window")

    return bitmap, image
