from __future__ import annotations

import argparse
import json
import math
import statistics
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass

from PIL import Image, ImageChops, ImageStat

from benchmark.pointer_scene import (
    BACKGROUND_COLOR as BACKGROUND_COLOR,
    LABELS as LABELS,
    MARKERS as MARKERS,
    SCALES,
    SCENE,
    SHAPES as SHAPES,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    Color,
    Frame,
    Scene,
    build_window_image,
    is_finite_number,
    require_platform_host as require_platform_host,
    scene_for_size,
    validate_color as validate_color,
    validate_frame as validate_frame,
    validate_scene,
)

WARM_UP_RUNS, MEASURED_RUNS = 2, 12
P95_PERCENT, MARKER_TOLERANCE = 95.0, 40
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


def validate_run_options(runs: object, warm_up_runs: object) -> RunOptions:
    """Return runs and warm-up counts after checking both are valid integers."""
    if isinstance(runs, bool) or not isinstance(runs, int) or runs < 1:
        raise ValueError("runs must be an integer of at least one and warm_up_runs non-negative")

    if isinstance(warm_up_runs, bool) or not isinstance(warm_up_runs, int) or warm_up_runs < 0:
        raise ValueError("runs must be an integer of at least one and warm_up_runs non-negative")

    return runs, warm_up_runs


def reference_image(image: object, frame: Frame) -> Image.Image:
    """Convert the full window image to Pillow and resize it to window point size."""
    from runtime.host import recognition
    picture = recognition.to_pil(image)
    return picture.resize((max(1, int(frame[2])), max(1, int(frame[3]))))


def candidate_image(image: object, frame: Frame) -> Image.Image:
    """Return the window through the production pointer image path at point size."""
    from runtime import pointerimage
    picture = pointerimage.at_points(image, list(frame))
    if not isinstance(picture, Image.Image):
        raise RuntimeError("the production pointer image path returned no picture")

    return picture


def compare_markers(reference: Image.Image, candidate: Image.Image, scene: Scene) -> tuple[MarkerCheck, ...]:
    """Compare each known center marker with its expected color in both pictures."""
    validate_scene(scene)
    if reference.mode != "RGB" or candidate.mode != "RGB":
        raise ValueError("images must be RGB")

    window, markers = scene[0], scene[3]
    checks = []
    for name, frame, expected in markers:
        across, down = _marker_center(window, frame, reference.size)
        if not _point_inside_image(across, down, reference.size):
            raise ValueError("the marker center is outside the image")

        reference_color = reference.getpixel((across, down))
        candidate_color = candidate.getpixel((across, down))
        matches = _colors_match(expected, reference_color, candidate_color)
        checks.append(MarkerCheck(name, expected, reference_color, candidate_color, matches))

    return tuple(checks)


def _marker_center(window: Frame, frame: Frame, image_size: tuple[int, int]) -> tuple[int, int]:
    width, height = image_size
    across = round((frame[0] + frame[2] / 2 - window[0]) * width / window[2])
    down = round((frame[1] + frame[3] / 2 - window[1]) * height / window[3])
    return across, down


def _point_inside_image(across: int, down: int, image_size: tuple[int, int]) -> bool:
    width, height = image_size
    return 0 <= across < width and 0 <= down < height


def _colors_match(expected: Color, reference_color: Color, candidate_color: Color) -> bool:
    pairs = ((reference_color, expected), (candidate_color, expected), (reference_color, candidate_color))
    return all(
        max(abs(left - right) for left, right in zip(actual, color)) <= MARKER_TOLERANCE
        for actual, color in pairs
    )


def mean_absolute_channel_difference(first: Image.Image, second: Image.Image) -> tuple[float, float, float, float]:
    """Mean absolute difference per RGB channel and overall between two same-sized RGB images."""
    if first.mode != "RGB" or second.mode != "RGB" or first.size != second.size:
        raise ValueError("images must match")

    red, green, blue = ImageStat.Stat(ImageChops.difference(first, second)).mean
    return round(red, 3), round(green, 3), round(blue, 3), round((red + green + blue) / 3, 3)


def summarize_timings(values_in_ms: Sequence[float]) -> tuple[int, float, float]:
    """Return count, median and p95 for non-negative millisecond measurements."""
    if not values_in_ms or not all(is_finite_number(timing) and float(timing) >= 0 for timing in values_in_ms):
        raise ValueError("timings must be finite non-negative numbers")

    ordered = sorted(float(timing) for timing in values_in_ms)
    index = math.ceil(P95_PERCENT / 100.0 * len(ordered)) - 1
    return len(ordered), round(float(statistics.median(ordered)), 3), round(ordered[max(index, 0)], 3)


def speedup_of(reference_ms: float, candidate_ms: float) -> float:
    """Return how many times faster the candidate is than the reference."""
    if (
        not is_finite_number(reference_ms)
        or float(reference_ms) < 0
        or not is_finite_number(candidate_ms)
        or float(candidate_ms) <= 0
    ):
        raise ValueError("reference_ms must be non-negative and candidate_ms must be positive")

    return round(float(reference_ms) / float(candidate_ms), 3)


def _warm_up_paths(image: object, window: Frame, warm_up_runs: int) -> None:
    for _ in range(warm_up_runs):
        reference_image(image, window)
        candidate_image(image, window)


def _measure_pictures(
    image: object,
    window: Frame,
    runs: int,
) -> tuple[Image.Image, Image.Image, list[float], list[float]]:
    reference_timings: list[float] = []
    candidate_timings: list[float] = []
    reference_picture: Image.Image
    candidate_picture: Image.Image
    for _ in range(runs):
        started = time.perf_counter()
        reference_picture = reference_image(image, window)
        reference_timings.append((time.perf_counter() - started) * 1000.0)
        started = time.perf_counter()
        candidate_picture = candidate_image(image, window)
        candidate_timings.append((time.perf_counter() - started) * 1000.0)

    return reference_picture, candidate_picture, reference_timings, candidate_timings


def measure_scale(scene: Scene, scale: int, options: RunOptions) -> ScaleSummary:
    """Measure both picture paths and compare their output for one scale."""
    runs, warm_up_runs = validate_run_options(*options)
    image = build_window_image(scene, scale)
    window = scene[0]
    _warm_up_paths(image, window, warm_up_runs)
    reference_picture, candidate_picture, reference_timings, candidate_timings = _measure_pictures(
        image,
        window,
        runs,
    )
    reference_rgb, candidate_rgb = reference_picture.convert("RGB"), candidate_picture.convert("RGB")
    expected_size = (max(1, round(window[2])), max(1, round(window[3])))
    checks = compare_markers(reference_rgb, candidate_rgb, scene)
    red, green, blue, overall = mean_absolute_channel_difference(reference_rgb, candidate_rgb)
    _, reference_median, reference_p95 = summarize_timings(reference_timings)
    _, candidate_median, candidate_p95 = summarize_timings(candidate_timings)
    sizes = reference_picture.size, candidate_picture.size

    return ScaleSummary(
        scale,
        *sizes,
        sizes[0] == sizes[1] == expected_size,
        all(check.matches for check in checks),
        checks,
        red,
        green,
        blue,
        overall,
        reference_median,
        reference_p95,
        candidate_median,
        candidate_p95,
        speedup_of(reference_median, candidate_median),
        speedup_of(reference_p95, candidate_p95),
    )


def run_benchmark(options: RunOptions = (MEASURED_RUNS, WARM_UP_RUNS), scene: Scene = SCENE) -> BenchmarkSummary:
    """Run both picture paths at every scale and return the JSON-ready summary."""
    runs, warm_up_runs = validate_run_options(*options)
    cases = tuple(measure_scale(scene, scale, (runs, warm_up_runs)) for scale in SCALES)
    return BenchmarkSummary(runs, warm_up_runs, SCALES, tuple(label[0] for label in scene[4]), cases)


def main(argv: Sequence[str] | None = None, run: Callable[..., BenchmarkSummary] = run_benchmark) -> int:
    """Print the pointer pixel benchmark summary as JSON and return its status."""
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.pointer_pixels",
        description="Compare picture paths.",
    )
    parser.add_argument("--runs", type=int, default=MEASURED_RUNS)
    parser.add_argument("--warm-up", type=int, default=WARM_UP_RUNS)
    parser.add_argument("--width", type=int, default=WINDOW_WIDTH)
    parser.add_argument("--height", type=int, default=WINDOW_HEIGHT)
    arguments = parser.parse_args(argv)

    try:
        summary = run((arguments.runs, arguments.warm_up), scene_for_size(arguments.width, arguments.height))
    except (ValueError, RuntimeError) as error:
        parser.exit(2, f"{parser.prog}: error: {error}\n")

    print(json.dumps(asdict(summary), ensure_ascii=False, indent=2))
    return 0 if _is_equivalent(summary) else 1


def _is_equivalent(summary: BenchmarkSummary) -> bool:
    if not summary.cases:
        return False

    return all(_is_equivalent_case(case) for case in summary.cases)


def _is_equivalent_case(case: ScaleSummary) -> bool:
    if not case.marker_checks:
        return False

    if not case.size_matches or case.reference_size != case.candidate_size or not case.orientation_matches:
        return False

    return all(check.matches for check in case.marker_checks)


if __name__ == "__main__":
    raise SystemExit(main())
