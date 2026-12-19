from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass

from PIL import Image

from benchmark import pointer_metrics, pointer_pixels
from benchmark.pointer_scene import Frame, Scene

WINDOW_WIDTH_POINTS = 1512
WINDOW_HEIGHT_POINTS = 982
RETINA_SCALE = 2
POINTER_SIDE = 1024
MEASURED_RUNS = 12
WARM_UP_RUNS = 2
RunOptions = tuple[int, int]
CurrentPreparer = Callable[[object, Frame, int], Image.Image]
DirectPreparer = Callable[[object, tuple[int, int]], Image.Image]

SMALL_TEXT_LABELS: tuple[tuple[str, tuple[float, float], float, tuple[int, int, int]], ...] = (
    ("Guardar", (760.0, 220.0), 9.0, (24, 28, 36)),
    ("Configuración", (760.0, 280.0), 10.0, (24, 28, 36)),
    ("¿Qué es esto?", (760.0, 340.0), 11.0, (24, 28, 36)),
    ("Send / Enviar", (760.0, 400.0), 9.0, (44, 24, 12)),
    ("Search", (760.0, 460.0), 8.0, (24, 28, 36)),
)


@dataclass(frozen=True)
class BenchmarkSummary:
    measured_runs: int
    warm_up_runs: int
    window_width_points: int
    window_height_points: int
    source_scale: int
    source_width: int
    source_height: int
    pointer_side: int
    target_width: int
    target_height: int
    current_size: tuple[int, int]
    direct_size: tuple[int, int]
    size_matches: bool
    orientation_matches: bool
    marker_checks: tuple[pointer_pixels.MarkerCheck, ...]
    small_text_checks: tuple[pointer_metrics.SmallTextCheck, ...]
    small_text_matches: bool
    difference_red: float
    difference_green: float
    difference_blue: float
    difference_overall: float
    current_p50_ms: float
    current_p95_ms: float
    direct_p50_ms: float
    direct_p95_ms: float


def benchmark_scene() -> Scene:
    """Return the 1512 by 982 point scene with pointer markers and small text."""
    base = pointer_pixels.scene_for_size(WINDOW_WIDTH_POINTS, WINDOW_HEIGHT_POINTS)
    window, background, shapes, markers, _ = base

    return window, background, shapes, markers, SMALL_TEXT_LABELS


def fitted_window_size(window: Frame, side: int) -> tuple[int, int]:
    """Return the point picture size after fitting its longest side to side."""
    if isinstance(side, bool) or not isinstance(side, int) or side < 1:
        raise ValueError("side must be a positive integer")

    width, height = max(1, int(window[2])), max(1, int(window[3]))
    longest = max(width, height)
    if longest <= side:
        return width, height

    scale = side / longest

    return max(1, round(width * scale)), max(1, round(height * scale))


def current_picture(image: object, window: Frame, side: int = POINTER_SIDE) -> Image.Image:
    """Return the picture prepared by the current pointer path and fitted to side."""
    from runtime import pointerimage

    points = pointer_pixels.candidate_image(image, window)
    fitted = pointerimage.fit_to_side(points, side)
    if not isinstance(fitted, Image.Image):
        raise RuntimeError("the current pointer pipeline returned no picture")

    return fitted


def direct_picture(image: object, size: tuple[int, int], graphics: object | None = None) -> Image.Image:
    """Draw the whole window image directly into a Core Graphics context of the target size."""
    width, height = size
    if width < 1 or height < 1:
        raise ValueError("width and height must be at least one pixel")

    from runtime import pixels
    quartz = graphics if graphics is not None else pointer_pixels.require_platform_host()

    return pixels.draw_window_picture(image, size, graphics=quartz)


@dataclass(frozen=True)
class ScaleSetup:
    runs: int = MEASURED_RUNS
    warm_up_runs: int = WARM_UP_RUNS
    scene: Scene | None = None
    current: CurrentPreparer = current_picture
    direct: DirectPreparer = direct_picture
    build_image: Callable[[Scene, int], object] = pointer_pixels.build_window_image


def run_benchmark(options: RunOptions = (MEASURED_RUNS, WARM_UP_RUNS)) -> BenchmarkSummary:
    """Run the synthetic pointer scale benchmark with the requested options."""
    runs, warm_up_runs = pointer_pixels.validate_run_options(*options)

    return measure_benchmark(ScaleSetup(runs=runs, warm_up_runs=warm_up_runs))


def measure_benchmark(setup: ScaleSetup = ScaleSetup()) -> BenchmarkSummary:
    """Measure both picture paths on the synthetic scene and return the summary."""
    runs, warm_up_runs = pointer_pixels.validate_run_options(setup.runs, setup.warm_up_runs)
    scene = setup.scene if setup.scene is not None else benchmark_scene()
    pointer_pixels.validate_scene(scene)
    window = scene[0]
    image = setup.build_image(scene, RETINA_SCALE)
    target_size = fitted_window_size(window, POINTER_SIDE)
    _warm_up(setup, image, window, target_size)
    current_image, direct_image, current_times, direct_times = _measure(
        setup, image, window, target_size
    )
    quality = pointer_metrics.compare_quality(
        current_image.convert("RGB"), direct_image.convert("RGB"), scene
    )
    _, current_p50, current_p95 = pointer_pixels.summarize_timings(current_times)
    _, direct_p50, direct_p95 = pointer_pixels.summarize_timings(direct_times)

    return BenchmarkSummary(
        measured_runs=runs, warm_up_runs=warm_up_runs,
        window_width_points=int(window[2]), window_height_points=int(window[3]),
        source_scale=RETINA_SCALE, source_width=round(window[2] * RETINA_SCALE),
        source_height=round(window[3] * RETINA_SCALE), pointer_side=POINTER_SIDE,
        target_width=target_size[0], target_height=target_size[1],
        current_size=current_image.size, direct_size=direct_image.size,
        size_matches=current_image.size == direct_image.size == target_size,
        orientation_matches=quality.orientation_matches,
        marker_checks=quality.marker_checks,
        small_text_checks=quality.small_text_checks,
        small_text_matches=quality.small_text_matches,
        difference_red=quality.difference_red,
        difference_green=quality.difference_green,
        difference_blue=quality.difference_blue,
        difference_overall=quality.difference_overall,
        current_p50_ms=current_p50, current_p95_ms=current_p95,
        direct_p50_ms=direct_p50, direct_p95_ms=direct_p95,
    )


def _warm_up(setup: ScaleSetup, image: object, window: Frame, target_size: tuple[int, int]) -> None:
    for _ in range(setup.warm_up_runs):
        setup.current(image, window, POINTER_SIDE)
        setup.direct(image, target_size)


def _measure(
    setup: ScaleSetup,
    image: object,
    window: Frame,
    target_size: tuple[int, int],
) -> tuple[Image.Image, Image.Image, list[float], list[float]]:
    current_times: list[float] = []
    direct_times: list[float] = []
    current_image: Image.Image | None = None
    direct_image: Image.Image | None = None
    for index in range(setup.runs):
        if index % 2 == 0:
            current_image, current_ms = _timed(lambda: setup.current(image, window, POINTER_SIDE))
            direct_image, direct_ms = _timed(lambda: setup.direct(image, target_size))
        else:
            direct_image, direct_ms = _timed(lambda: setup.direct(image, target_size))
            current_image, current_ms = _timed(lambda: setup.current(image, window, POINTER_SIDE))
        current_times.append(current_ms)
        direct_times.append(direct_ms)
    if current_image is None or direct_image is None:
        raise RuntimeError("no picture was produced")

    return current_image, direct_image, current_times, direct_times


def _timed(work: Callable[[], Image.Image]) -> tuple[Image.Image, float]:
    started = time.perf_counter()
    picture = work()
    elapsed_ms = (time.perf_counter() - started) * 1000.0

    return picture, elapsed_ms


def main(
    argv: Sequence[str] | None = None,
    run: Callable[[RunOptions], BenchmarkSummary] = run_benchmark,
) -> int:
    """Print the pointer scale benchmark summary as JSON and return its status."""
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.pointer_scale",
        description="Compare pointer image preparation at 1512 by 982 points on Retina.",
    )
    parser.add_argument("--runs", type=int, default=MEASURED_RUNS)
    parser.add_argument("--warm-up", type=int, default=WARM_UP_RUNS)
    arguments = parser.parse_args(argv)

    try:
        options = pointer_pixels.validate_run_options(arguments.runs, arguments.warm_up)
    except ValueError as error:
        parser.exit(2, f"{parser.prog}: error: {error}\n")

    try:
        summary = run(options)
    except (ValueError, RuntimeError) as error:
        parser.exit(2, f"{parser.prog}: error: {error}\n")

    print(json.dumps(asdict(summary), ensure_ascii=False, indent=2))

    return 0 if _is_equivalent(summary) else 1


def _is_equivalent(summary: BenchmarkSummary) -> bool:
    if not summary.size_matches or not summary.orientation_matches:
        return False

    if not summary.marker_checks or not summary.small_text_checks:
        return False

    return all(check.matches for check in summary.marker_checks) and summary.small_text_matches


if __name__ == "__main__":
    raise SystemExit(main())
