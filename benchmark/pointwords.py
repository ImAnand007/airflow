from __future__ import annotations

import io
import statistics
import time
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFont

from runtime import pointwords

SCALE = 2
WINDOW = [0.0, 0.0, 400.0, 200.0]
POINT = (200.0, 100.0)
FONTS = (("SF Pro", "/System/Library/Fonts/SFNS.ttf"), ("Helvetica", "/System/Library/Fonts/Helvetica.ttc"))
SIZES_IN_POINTS = (13, 15, 17)
LIGHT = ((245, 245, 245), (20, 20, 20))
DARK = ((32, 32, 32), (238, 238, 238))
BACKGROUNDS = (LIGHT, DARK)
PLACEMENTS = ("center", "left")
REGIONS_IN_POINTS = ((300.0, 88.0), (288.0, 84.0), (256.0, 76.0), (248.0, 88.0), (240.0, 84.0), (220.0, 64.0))
LEVELS = ("accurate", "fast")
WORDS = (
    "Enviar", "Send", "Pagar", "Pay now", "Eliminar", "Delete", "Comprar", "Cancelar",
    "Guardar", "Save", "Aceptar", "Accept", "Cerrar", "Close", "Continuar", "Continue",
    "Descargar", "Download", "Buscar", "Search", "Siguiente", "Next", "Compartir", "Share",
    "Editar cuenta", "Delete account",
)


@dataclass
class Reading:
    """What one level and region read over every word, size, background, placement and font."""

    exact: int = 0
    total: int = 0
    exact_by_size: dict[int, int] = field(default_factory=dict)
    total_by_size: dict[int, int] = field(default_factory=dict)
    times: list[float] = field(default_factory=list)
    misses: list[str] = field(default_factory=list)

    @property
    def median_milliseconds(self) -> float:
        return statistics.median(self.times)


def _render(font_path: str, word: str, size_in_points: int,
            background: tuple[tuple[int, int, int], tuple[int, int, int]], placement: str) -> Image.Image:
    """The word on a light or a dark plate at the screen's 2x scale, centered on the point or with
    its left edge at the point: the second is the worst case for how far the region must reach."""
    image = Image.new("RGB", (int(WINDOW[2] * SCALE), int(WINDOW[3] * SCALE)), background[0])
    font = ImageFont.truetype(font_path, size_in_points * SCALE)
    draw = ImageDraw.Draw(image)
    left, top, right, bottom = draw.textbbox((0, 0), word, font=font)
    width, height = right - left, bottom - top
    start_x = POINT[0] * SCALE - (width / 2 if placement == "center" else 0) - left
    start_y = POINT[1] * SCALE - height / 2 - top
    draw.text((start_x, start_y), word, font=font, fill=background[1])
    return image


def _bitmap(image: Image.Image):
    """The image as a bitmap. The caller keeps it while its CGImage is read: the CGImage only
    borrows the bitmap's pixels, and letting the bitmap go reads an empty picture instead."""
    import AppKit
    encoded = io.BytesIO()
    image.save(encoded, format="PNG")
    return AppKit.NSBitmapImageRep.alloc().initWithData_(encoded.getvalue())


def _sweep(level: str, region: tuple[float, float]) -> Reading:
    """One pass over every word, size, background, placement and font, for the level and region."""
    pointwords.WORDS_RECOGNITION_LEVEL = level
    pointwords.WORDS_REACH_IN_POINTS = (region[0] / 2.0, region[1] / 2.0)
    reading = Reading()
    for font_name, font_path in FONTS:
        for word in WORDS:
            for size_in_points in SIZES_IN_POINTS:
                for background in BACKGROUNDS:
                    for placement in PLACEMENTS:
                        bitmap = _bitmap(_render(font_path, word, size_in_points, background, placement))
                        started = time.perf_counter()
                        read = pointwords.words_at(0, POINT[0], POINT[1], window=(bitmap.CGImage(), WINDOW))
                        reading.times.append((time.perf_counter() - started) * 1000.0)
                        reading.total += 1
                        reading.total_by_size[size_in_points] = reading.total_by_size.get(size_in_points, 0) + 1
                        if read == word:
                            reading.exact += 1
                            reading.exact_by_size[size_in_points] = reading.exact_by_size.get(size_in_points, 0) + 1
                        else:
                            reading.misses.append(f"{font_name} {word} {size_in_points}pt {placement} -> {read!r}")
    return reading


def _warm_up() -> None:
    """The recogniser answers nothing on the first request of a process, as its model loads:
    pay that once, on a throwaway image, before any measurement."""
    bitmap = _bitmap(_render(FONTS[0][1], "Guardar", 15, LIGHT, "center"))
    pointwords.words_at(0, POINT[0], POINT[1], window=(bitmap.CGImage(), WINDOW))


def _print_table(readings: dict[tuple[str, tuple[float, float]], Reading]) -> None:
    print(f"{'level':10s} {'region (points)':16s} {'exact':11s} {'median ms':>10s}")
    for level in LEVELS:
        for region in REGIONS_IN_POINTS:
            reading = readings[(level, region)]
            print(f"{level:10s} {region[0]:.0f} x {region[1]:<10.0f} {reading.exact:>3d}/{reading.total:<7d} "
                  f"{reading.median_milliseconds:>10.1f}")


def _print_sizes(readings: dict[tuple[str, tuple[float, float]], Reading]) -> None:
    print()
    for size_in_points in SIZES_IN_POINTS:
        parts = []
        for level in LEVELS:
            reading = readings[(level, REGIONS_IN_POINTS[0])]
            parts.append(f"{level} {reading.exact_by_size.get(size_in_points, 0)}/"
                         f"{reading.total_by_size.get(size_in_points, 0)}")
        print(f"size {size_in_points}: " + "   ".join(parts))


def _print_misses(readings: dict[tuple[str, tuple[float, float]], Reading]) -> None:
    print()
    for level in LEVELS:
        for missed in readings[(level, REGIONS_IN_POINTS[0])].misses:
            print(f"{level:10s} missed: {missed}")


def main() -> int:
    """`python -m benchmark.pointwords`: how well and how fast the words under a point are read,
    per level and region, on images built in memory. No screen is captured."""
    _warm_up()
    readings = {(level, region): _sweep(level, region) for level in LEVELS for region in REGIONS_IN_POINTS}
    _print_table(readings)
    _print_sizes(readings)
    _print_misses(readings)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
