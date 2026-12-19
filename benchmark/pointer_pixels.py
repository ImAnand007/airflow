from __future__ import annotations

import argparse
import json
import math
import statistics
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass

from PIL import Image, ImageChops, ImageStat

SCALES = (1, 2)
WARM_UP_RUNS = 2
MEASURED_RUNS = 12
P95_PERCENT = 95.0
MARKER_TOLERANCE = 40
FONT_NAME = b"Helvetica"
WINDOW_FRAME: tuple[float, float, float, float] = (0.0, 0.0, 640.0, 400.0)
BACKGROUND_COLOR = (244, 246, 250)
Color = tuple[int, int, int]
Frame = tuple[float, float, float, float]
Shape = tuple[str, Frame, Color]
Label = tuple[str, tuple[float, float], float, Color]
Scene = tuple[Frame, Color, tuple[Shape, ...], tuple[Shape, ...], tuple[Label, ...]]
RunOptions = tuple[int, int]


@dataclass(frozen=True)
class MarkerCheck:
    name: str
    expected_color: Color
    reference_color: Color
    candidate_color: Color
    matches: bool


@dataclass(frozen=True)
class ScaleSummary:
    scale: int
    reference_size: tuple[int, int]
    candidate_size: tuple[int, int]
    size_matches: bool
    orientation_matches: bool
    marker_checks: tuple[MarkerCheck, ...]
    difference_red: float
    difference_green: float
    difference_blue: float
    difference_overall: float
    reference_median_ms: float
    reference_p95_ms: float
    candidate_median_ms: float
    candidate_p95_ms: float
    median_speedup: float
    p95_speedup: float


@dataclass(frozen=True)
class BenchmarkSummary:
    measured_runs: int
    warm_up_runs: int
    scales: tuple[int, ...]
    labels: tuple[str, ...]
    cases: tuple[ScaleSummary, ...]


SHAPES: tuple[Shape, ...] = (
    ("header", (24.0, 16.0, 592.0, 44.0), (208, 220, 236)),
    ("sidebar", (24.0, 76.0, 132.0, 304.0), (226, 234, 242)),
)
MARKERS: tuple[Shape, ...] = (
    ("top_left", (36.0, 28.0, 16.0, 12.0), (220, 44, 44)),
    ("top_right", (590.0, 68.0, 14.0, 14.0), (30, 168, 78)),
    ("bottom_left", (58.0, 350.0, 16.0, 12.0), (42, 88, 224)),
    ("bottom_right", (548.0, 342.0, 12.0, 12.0), (232, 184, 28)),
)
LABELS: tuple[Label, ...] = (
    ("Send / Enviar", (188.0, 44.0), 16.0, (20, 24, 32)),
    ("Guardar", (44.0, 108.0), 14.0, (24, 28, 36)),
    ("Configuración", (44.0, 238.0), 13.0, (24, 28, 36)),
    ("¿Qué es esto?", (44.0, 290.0), 12.0, (24, 28, 36)),
    ("Search / Buscar", (208.0, 304.0), 14.0, (44, 24, 12)),
)
SCENE: Scene = WINDOW_FRAME, BACKGROUND_COLOR, SHAPES, MARKERS, LABELS


def validate_frame(frame: object) -> Frame:
    """Return a frame as four finite numbers with positive width and height."""
    if not isinstance(frame, (list, tuple)) or len(frame) != 4:
        raise ValueError("a frame needs four coordinates")
    if not all(_is_finite_number(coordinate) for coordinate in frame):
        raise ValueError("frame coordinates must be finite numbers")
    left, top, width, height = (float(coordinate) for coordinate in frame)
    if width <= 0 or height <= 0:
        raise ValueError("frame width and height must be positive")
    return left, top, width, height


def validate_color(color: object) -> Color:
    """Return a color as three integer channel values from zero to 255."""
    if not isinstance(color, (list, tuple)) or len(color) != 3:
        raise ValueError("a color needs three channels")
    if any(isinstance(channel, bool) or not isinstance(channel, int) or not 0 <= channel <= 255 for channel in color):
        raise ValueError("color channels must be integers from zero to 255")
    return int(color[0]), int(color[1]), int(color[2])


def validate_scene(scene: Scene) -> None:
    """Reject an invalid synthetic scene before rendering or measuring it."""
    window, background, shapes, markers, labels = scene
    window = validate_frame(window)
    validate_color(background)
    if not shapes or not markers or not labels:
        raise ValueError("a scene needs shapes, markers and labels")
    names = [shape[0] for shape in (*shapes, *markers)]
    if any(not name.strip() for name in names) or len(set(names)) != len(names):
        raise ValueError("shape names must be non-empty and unique")
    for name, frame, color in (*shapes, *markers):
        validate_color(color)
        frame = validate_frame(frame)
        if (frame[0] < window[0] or frame[1] < window[1] or frame[0] + frame[2] > window[0] + window[2]
                or frame[1] + frame[3] > window[1] + window[3]):
            raise ValueError(f"{name} must stay inside the window frame")
    colors = [shape[2] for shape in markers]
    if len(set(colors)) != len(colors) or background in colors:
        raise ValueError("marker colors must differ from each other and the background")
    for text, position, size, color in labels:
        validate_color(color)
        if not text.strip() or not _is_finite_number(size) or float(size) <= 0:
            raise ValueError("labels need text and a finite positive size")
        if not isinstance(position, (list, tuple)) or len(position) != 2 or not all(
                _is_finite_number(coordinate) for coordinate in position):
            raise ValueError("a label baseline needs two finite coordinates")
        if not all(window[index] <= position[index] <= window[index] + window[index + 2] for index in (0, 1)):
            raise ValueError("label baseline must stay inside the window frame")


def validate_run_options(runs: object, warm_up_runs: object) -> RunOptions:
    """Return runs and warm-up counts after checking both are valid integers."""
    if isinstance(runs, bool) or not isinstance(runs, int) or runs < 1:
        raise ValueError("runs must be an integer of at least one")
    if isinstance(warm_up_runs, bool) or not isinstance(warm_up_runs, int) or warm_up_runs < 0:
        raise ValueError("warm_up_runs must be a non-negative integer")
    return runs, warm_up_runs


def build_window_image(scene: Scene, scale: int) -> object:
    """Draw a synthetic scene as an in-memory Core Graphics window image."""
    validate_scene(scene)
    if isinstance(scale, bool) or not isinstance(scale, int) or scale not in SCALES:
        raise ValueError(f"scale must be one of {SCALES}")
    import Quartz
    window, background, shapes, markers, labels = scene
    width, height = round(window[2] * scale), round(window[3] * scale)
    context = Quartz.CGBitmapContextCreate(
        None, width, height, 8, width * 4, Quartz.CGColorSpaceCreateDeviceRGB(),
        Quartz.kCGImageAlphaNoneSkipFirst | Quartz.kCGBitmapByteOrder32Little,
    )
    if context is None:
        raise RuntimeError("the synthetic window bitmap could not be created")
    for frame, color in ((window, background), *((shape[1], shape[2]) for shape in (*shapes, *markers))):
        left, top = (frame[0] - window[0]) * scale, (frame[1] - window[1]) * scale
        rectangle = left, window[3] * scale - top - frame[3] * scale, frame[2] * scale, frame[3] * scale
        red, green, blue = color
        Quartz.CGContextSetRGBFillColor(context, red / 255.0, green / 255.0, blue / 255.0, 1.0)
        Quartz.CGContextFillRect(context, Quartz.CGRectMake(*rectangle))
    for text, position, size, color in labels:
        red, green, blue = color
        Quartz.CGContextSetRGBFillColor(context, red / 255.0, green / 255.0, blue / 255.0, 1.0)
        Quartz.CGContextSelectFont(context, FONT_NAME, size * scale, Quartz.kCGEncodingMacRoman)
        Quartz.CGContextSetTextDrawingMode(context, Quartz.kCGTextFill)
        encoded = text.encode("mac_roman")
        left = (position[0] - window[0]) * scale
        baseline = (window[1] + window[3] - position[1]) * scale
        Quartz.CGContextShowTextAtPoint(context, left, baseline, encoded, len(encoded))
    return Quartz.CGBitmapContextCreateImage(context)


def reference_image(image: object, frame: Frame) -> Image.Image:
    """Convert the full window image to Pillow and resize it to window point size."""
    from runtime.host import recognition
    picture = recognition.to_pil(image)
    return picture.resize((max(1, int(frame[2])), max(1, int(frame[3]))))


def candidate_image(image: object, frame: Frame) -> Image.Image:
    """Crop and scale the window inside Core Graphics, then read its bytes as Pillow."""
    from runtime import pixels
    window_frame = list(frame)
    return pixels.as_rgb_image(pixels.crop_in_points(image, window_frame, list(window_frame)))


def compare_markers(reference: Image.Image, candidate: Image.Image, scene: Scene) -> tuple[MarkerCheck, ...]:
    """Compare each known center marker with its expected color in both pictures."""
    validate_scene(scene)
    if reference.mode != "RGB" or candidate.mode != "RGB": raise ValueError("images must be RGB")
    window, markers = scene[0], scene[3]
    checks = []
    for name, frame, expected in markers:
        across = round((frame[0] + frame[2] / 2 - window[0]) * reference.width / window[2])
        down = round((frame[1] + frame[3] / 2 - window[1]) * reference.height / window[3])
        if not 0 <= across < reference.width or not 0 <= down < reference.height:
            raise ValueError("the marker center is outside the image")
        reference_color = tuple(int(channel) for channel in reference.getpixel((across, down))[:3])
        candidate_color = tuple(int(channel) for channel in candidate.getpixel((across, down))[:3])
        matches = all(max(abs(left - right) for left, right in zip(actual, color)) <= MARKER_TOLERANCE
                      for actual, color in ((reference_color, expected), (candidate_color, expected),
                                            (reference_color, candidate_color)))
        checks.append(MarkerCheck(name, expected, reference_color, candidate_color, matches))
    return tuple(checks)


def mean_absolute_channel_difference(first: Image.Image, second: Image.Image) -> tuple[float, float, float, float]:
    """Mean absolute difference per RGB channel and overall between two same-sized RGB images."""
    if first.mode != "RGB" or second.mode != "RGB": raise ValueError("images must be RGB")
    if first.size != second.size:
        raise ValueError("images must have the same size")
    red, green, blue = ImageStat.Stat(ImageChops.difference(first, second)).mean
    return round(red, 3), round(green, 3), round(blue, 3), round((red + green + blue) / 3, 3)


def summarize_timings(values_in_ms: Sequence[float]) -> tuple[int, float, float]:
    """Return count, median and p95 for non-negative millisecond measurements."""
    if not values_in_ms:
        raise ValueError("at least one timing is needed")
    if not all(_is_finite_number(timing) and float(timing) >= 0 for timing in values_in_ms):
        raise ValueError("timings must be finite non-negative numbers")
    ordered = sorted(float(timing) for timing in values_in_ms)
    index = math.ceil(P95_PERCENT / 100.0 * len(ordered)) - 1
    return len(ordered), round(float(statistics.median(ordered)), 3), round(ordered[max(index, 0)], 3)


def speedup_of(reference_ms: float, candidate_ms: float) -> float:
    """Return how many times faster the candidate is than the reference."""
    if not _is_finite_number(reference_ms) or float(reference_ms) < 0:
        raise ValueError("reference_ms must be a finite non-negative number")
    if not _is_finite_number(candidate_ms) or float(candidate_ms) <= 0:
        raise ValueError("candidate_ms must be a finite positive number")
    return round(float(reference_ms) / float(candidate_ms), 3)


def measure_scale(scene: Scene, scale: int, options: RunOptions) -> ScaleSummary:
    """Measure both picture paths and compare their output for one scale."""
    validate_scene(scene)
    runs, warm_up_runs = validate_run_options(*options)
    image, window = build_window_image(scene, scale), scene[0]
    for _ in range(warm_up_runs):
        reference_image(image, window)
        candidate_image(image, window)
    reference_timings, candidate_timings = [], []
    for _ in range(runs):
        started = time.perf_counter()
        reference_picture = reference_image(image, window)
        reference_timings.append((time.perf_counter() - started) * 1000.0)
        started = time.perf_counter()
        candidate_picture = candidate_image(image, window)
        candidate_timings.append((time.perf_counter() - started) * 1000.0)
    reference_rgb, candidate_rgb = reference_picture.convert("RGB"), candidate_picture.convert("RGB")
    expected_size = (max(1, round(window[2])), max(1, round(window[3])))
    checks = compare_markers(reference_rgb, candidate_rgb, scene)
    red, green, blue, overall = mean_absolute_channel_difference(reference_rgb, candidate_rgb)
    _, reference_median, reference_p95 = summarize_timings(reference_timings)
    _, candidate_median, candidate_p95 = summarize_timings(candidate_timings)
    return ScaleSummary(
        scale, reference_picture.size, candidate_picture.size,
        reference_picture.size == candidate_picture.size == expected_size,
        all(check.matches for check in checks), checks, red, green, blue, overall,
        reference_median, reference_p95, candidate_median, candidate_p95,
        speedup_of(reference_median, candidate_median), speedup_of(reference_p95, candidate_p95),
    )


def run_benchmark(options: RunOptions = (MEASURED_RUNS, WARM_UP_RUNS), scene: Scene = SCENE) -> BenchmarkSummary:
    """Run both picture paths at every scale and return the JSON-ready summary."""
    runs, warm_up_runs = validate_run_options(*options)
    validate_scene(scene)
    cases = tuple(measure_scale(scene, scale, (runs, warm_up_runs)) for scale in SCALES)
    labels = tuple(label[0] for label in scene[4])
    return BenchmarkSummary(runs, warm_up_runs, SCALES, labels, cases)


def main(argv: Sequence[str] | None = None) -> int:
    """Print the pointer pixel benchmark summary as JSON."""
    parser = argparse.ArgumentParser(prog="python -m benchmark.pointer_pixels", description="Compare picture paths.")
    parser.add_argument("--runs", type=int, default=MEASURED_RUNS)
    parser.add_argument("--warm-up", type=int, default=WARM_UP_RUNS)
    arguments = parser.parse_args(argv)
    if arguments.runs < 1 or arguments.warm_up < 0:
        parser.error("runs must be at least one and warm-up must not be negative")
    summary = run_benchmark(validate_run_options(arguments.runs, arguments.warm_up))
    print(json.dumps(asdict(summary), ensure_ascii=False, indent=2))
    return 0


def _is_finite_number(number: object) -> bool:
    return not isinstance(number, bool) and isinstance(number, (int, float)) and math.isfinite(float(number))


if __name__ == "__main__":
    raise SystemExit(main())
