from __future__ import annotations

import io

from PIL import Image, ImageDraw, ImageFont

from runtime import pointwords

WORD = "Enviar"
SIZE_IN_POINTS = 15
FONT_PATH = "/System/Library/Fonts/SFNS.ttf"
SCALE = 2
WINDOW = [0.0, 0.0, 400.0, 200.0]
POINT = (200.0, 100.0)


def _render_word(word: str, size_in_points: int) -> Image.Image:
    width = int(WINDOW[2] * SCALE)
    height = int(WINDOW[3] * SCALE)
    image = Image.new("RGB", (width, height), (245, 245, 245))
    font = ImageFont.truetype(FONT_PATH, size_in_points * SCALE)
    draw = ImageDraw.Draw(image)
    left, top, right, bottom = draw.textbbox((0, 0), word, font=font)
    x = POINT[0] * SCALE - (right - left) / 2 - left
    y = POINT[1] * SCALE - (bottom - top) / 2 - top
    draw.text((x, y), word, font=font, fill=(20, 20, 20))

    return image


def _bitmap(image: Image.Image) -> object | None:
    # Quartz must load before AppKit so NSBitmapImageRep.CGImage() returns a usable image.
    import Quartz
    import AppKit

    encoded = io.BytesIO()
    image.save(encoded, format="PNG")

    bitmap = AppKit.NSBitmapImageRep.alloc().initWithData_(encoded.getvalue())
    if bitmap is None:
        return None

    cg_image = bitmap.CGImage()
    if cg_image is None:
        return None

    width = int(Quartz.CGImageGetWidth(cg_image))
    height = int(Quartz.CGImageGetHeight(cg_image))
    if (width, height) != image.size:
        return None

    return bitmap


def _read_rendered_word() -> str:
    bitmap = _bitmap(_render_word(WORD, SIZE_IN_POINTS))
    if bitmap is None:
        return ""

    window = (bitmap.CGImage(), WINDOW)

    return pointwords.words_at(0, POINT[0], POINT[1], window=window)


def main() -> int:
    """`python -m benchmark.point_ocr`: read a rendered word with this Mac's recogniser.

    Draws the word in memory, captures no screen and returns 0 when it is read exactly.
    """
    read = _read_rendered_word()
    print(f"{WORD!r}: {read!r}")

    return 0 if read == WORD else 1


if __name__ == "__main__":
    raise SystemExit(main())
