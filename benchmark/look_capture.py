"""What a picture of the screen costs, with no screen: one window image built in memory.

    python -m benchmark.look_capture

Prints the median over 20 runs of the old path (a full Retina image through a PNG and back, then
Pillow for the crop, the scale, the rulers and the JPEG) and of the new one (the crop and the
scale inside Core Graphics, then Pillow only for the rulers and the JPEG), for the 1512x784 point
surface measured live inside a 1512x982 point window at 2x.
"""
from __future__ import annotations

import base64
import io
import statistics
import time

from PIL import Image, ImageDraw

WINDOW = [0.0, 0.0, 1512.0, 982.0]
ELEMENT = [0.0, 0.0, 1512.0, 784.0]
PIXELS_PER_POINT = 2
RUNS = 20
RULER_EVERY_IN_POINTS = 100
RULER_COLOR = (255, 0, 80)
JPEG_QUALITY = 70


def window_image():
    """A 3024x1964 Core Graphics image, as the window would look at 2x."""
    import Quartz
    width, height = int(WINDOW[2]) * PIXELS_PER_POINT, int(WINDOW[3]) * PIXELS_PER_POINT
    context = Quartz.CGBitmapContextCreate(None, width, height, 8, width * 4, Quartz.CGColorSpaceCreateDeviceRGB(),
                                           Quartz.kCGImageAlphaNoneSkipFirst | Quartz.kCGBitmapByteOrder32Little)
    Quartz.CGContextSetRGBFillColor(context, 0.2, 0.4, 0.6, 1.0)
    Quartz.CGContextFillRect(context, Quartz.CGRectMake(0, 0, width, height))
    return Quartz.CGBitmapContextCreateImage(context)


def old_path(image):
    """The whole Retina image as Pillow, then the crop, the scale, the rulers and the JPEG."""
    from runtime import vision
    started = time.perf_counter()
    whole = vision.to_pil(image)
    part = whole.crop(_crop_in_pixels(whole.width / WINDOW[2]))
    part = part.resize((round(ELEMENT[2]), round(ELEMENT[3])), Image.LANCZOS).convert("RGB")
    _draw_rulers(part)
    return _elapsed(started), _data_url(part)


def new_path(image):
    """The crop and the scale in Core Graphics, then the rulers and the JPEG."""
    from runtime import pixels
    started = time.perf_counter()
    part = pixels.as_rgb_image(pixels.crop_in_points(image, WINDOW, ELEMENT))
    _draw_rulers(part)
    return _elapsed(started), _data_url(part)


def _crop_in_pixels(scale: float) -> tuple[int, int, int, int]:
    left, top = (ELEMENT[0] - WINDOW[0]) * scale, (ELEMENT[1] - WINDOW[1]) * scale
    return (round(left), round(top), round(left + ELEMENT[2] * scale), round(top + ELEMENT[3] * scale))


def _draw_rulers(part) -> None:
    pen = ImageDraw.Draw(part)
    for across in range(0, part.width, RULER_EVERY_IN_POINTS):
        pen.line([(across, 0), (across, 10)], fill=RULER_COLOR, width=2)
        pen.text((across + 3, 1), str(across), fill=RULER_COLOR)
    for down in range(RULER_EVERY_IN_POINTS, part.height, RULER_EVERY_IN_POINTS):
        pen.line([(0, down), (10, down)], fill=RULER_COLOR, width=2)
        pen.text((13, down - 6), str(down), fill=RULER_COLOR)


def _data_url(part) -> str:
    encoded = io.BytesIO()
    part.save(encoded, "JPEG", quality=JPEG_QUALITY)
    return "data:image/jpeg;base64," + base64.b64encode(encoded.getvalue()).decode()


def _elapsed(started: float) -> float:
    return round((time.perf_counter() - started) * 1e3, 1)


def median_of(work, image, runs: int = RUNS) -> float:
    """The median milliseconds of one path over several runs, after one warm-up."""
    work(image)
    return round(statistics.median(work(image)[0] for _ in range(runs)), 1)


def main() -> None:
    image = window_image()
    print(f"a {int(WINDOW[2])}x{int(WINDOW[3])} point window at {PIXELS_PER_POINT}x, "
          f"cropped to {round(ELEMENT[2])}x{round(ELEMENT[3])} points")
    print(f"BEFORE (old path) {median_of(old_path, image)} ms")
    print(f"AFTER  (new path) {median_of(new_path, image)} ms")


if __name__ == "__main__":
    main()
