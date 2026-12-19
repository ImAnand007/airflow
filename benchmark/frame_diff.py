from __future__ import annotations

import json
import math
import statistics
import time
from dataclasses import asdict, dataclass

from PIL import Image, ImageDraw

from benchmark import frames
from runtime import look
from runtime.snapshot import Element

IDENTICAL = "identical"
ONE_CHANGE = "one-change"
RESIZED = "resized"
VARIANTS = (IDENTICAL, ONE_CHANGE, RESIZED)
EQUALITY_METHOD = "pillow-tobytes-bytes-equality"
CHANGE_SIZE_IN_POINTS = 16
RESIZE_FRACTION = 0.75
WARM_UP_RUNS = frames.WARM_UP_RUNS
MEASURED_RUNS = frames.MEASURED_RUNS
P95_FRACTION = frames.P95_FRACTION


@dataclass(frozen=True)
class Case:
    name: str
    variant: str
    frame_case: frames.Case


@dataclass(frozen=True)
class CaseSummary:
    name: str
    variant: str
    scale: int
    reference_width: int
    reference_height: int
    candidate_width: int
    candidate_height: int
    frames_equal: bool
    renders_equal: bool
    equality_median_ms: float
    equality_p95_ms: float
    rendering_median_ms: float
    rendering_p95_ms: float
    reuse_median_ms: float
    saved_median_ms: float
    equality_runs_ms: list[float]
    rendering_runs_ms: list[float]
    reuse_runs_ms: list[float]


@dataclass(frozen=True)
class BenchmarkSummary:
    warm_up_runs: int
    measured_runs: int
    equality_method: str
    cases: list[CaseSummary]


@dataclass(frozen=True)
class _Frames:
    reference: Image.Image
    candidate: Image.Image
    window_frame: list[float]
    shown: Element
    reference_picture: look.Picture


@dataclass(frozen=True)
class _Measurements:
    frames_equal: bool
    renders_equal: bool
    equality_runs_ms: list[float]
    rendering_runs_ms: list[float]
    reuse_runs_ms: list[float]


def build_cases() -> list[Case]:
    """Return identical, one-change and resized window frame cases at each scale."""
    window_cases = [case for case in frames.build_cases() if case.element_frame == frames.WINDOW_FRAME]

    return [
        Case(f"{case.name}-{variant}", variant, case)
        for case in window_cases
        for variant in VARIANTS
    ]


def frames_are_equal(first: Image.Image, second: Image.Image) -> bool:
    """Whether two frames share size, mode and exact pixel bytes."""
    if first.size != second.size or first.mode != second.mode:
        return False

    return first.tobytes() == second.tobytes()


def measure_case(
    case: Case,
    warm_up_runs: int = WARM_UP_RUNS,
    runs: int = MEASURED_RUNS,
) -> CaseSummary:
    """Measure cheap frame equality against full rendering for one scenario."""
    if warm_up_runs < 0:
        raise ValueError("warm_up_runs must not be negative")
    if runs < 1:
        raise ValueError("runs must be at least one")

    reference = frames.synthetic_window(case.frame_case.scale)
    candidate = _candidate_for(reference, case)
    window_frame = list(frames.WINDOW_FRAME)
    shown = frames._shown_element(case.frame_case)
    reference_picture = look._picture(reference, window_frame, shown, time.perf_counter())
    pair = _Frames(reference, candidate, window_frame, shown, reference_picture)
    _warm_up(pair, warm_up_runs)
    measurement = _measure_runs(pair, runs)
    saved_runs = [
        _saved_ms(rendering, reuse)
        for rendering, reuse in zip(measurement.rendering_runs_ms, measurement.reuse_runs_ms)
    ]

    return CaseSummary(
        name=case.name,
        variant=case.variant,
        scale=case.frame_case.scale,
        reference_width=reference.width,
        reference_height=reference.height,
        candidate_width=candidate.width,
        candidate_height=candidate.height,
        frames_equal=measurement.frames_equal,
        renders_equal=measurement.renders_equal,
        equality_median_ms=_median(measurement.equality_runs_ms),
        equality_p95_ms=_p95(measurement.equality_runs_ms),
        rendering_median_ms=_median(measurement.rendering_runs_ms),
        rendering_p95_ms=_p95(measurement.rendering_runs_ms),
        reuse_median_ms=_median(measurement.reuse_runs_ms),
        saved_median_ms=_median(saved_runs),
        equality_runs_ms=[round(elapsed, 3) for elapsed in measurement.equality_runs_ms],
        rendering_runs_ms=[round(elapsed, 3) for elapsed in measurement.rendering_runs_ms],
        reuse_runs_ms=[round(elapsed, 3) for elapsed in measurement.reuse_runs_ms],
    )


def run_benchmark(
    warm_up_runs: int = WARM_UP_RUNS,
    runs: int = MEASURED_RUNS,
) -> BenchmarkSummary:
    """Run every frame difference scenario and return timing and equality summaries."""
    cases = [measure_case(case, warm_up_runs, runs) for case in build_cases()]

    return BenchmarkSummary(
        warm_up_runs=warm_up_runs,
        measured_runs=runs,
        equality_method=EQUALITY_METHOD,
        cases=cases,
    )


def _candidate_for(reference: Image.Image, case: Case) -> Image.Image:
    if case.variant == IDENTICAL:
        return reference.copy()
    if case.variant == ONE_CHANGE:
        return _changed_frame(reference, case.frame_case.scale)
    if case.variant == RESIZED:
        return _resized_frame(reference)

    raise ValueError(f"unknown frame variant: {case.variant}")


def _changed_frame(reference: Image.Image, scale: int) -> Image.Image:
    changed = reference.copy()
    size = CHANGE_SIZE_IN_POINTS * scale
    left = (changed.width - size) // 2
    top = (changed.height - size) // 2
    ImageDraw.Draw(changed).rectangle([left, top, left + size - 1, top + size - 1], fill=(0, 0, 0))

    return changed


def _resized_frame(reference: Image.Image) -> Image.Image:
    width = max(1, round(reference.width * RESIZE_FRACTION))
    height = max(1, round(reference.height * RESIZE_FRACTION))

    return reference.resize((width, height), Image.Resampling.LANCZOS)


def _warm_up(pair: _Frames, warm_up_runs: int) -> None:
    for _ in range(warm_up_runs):
        frames_are_equal(pair.reference, pair.candidate)
        look._picture(pair.candidate, pair.window_frame, pair.shown, time.perf_counter())


def _measure_runs(pair: _Frames, runs: int) -> _Measurements:
    equality_runs_ms: list[float] = []
    rendering_runs_ms: list[float] = []
    reuse_runs_ms: list[float] = []
    frames_equal = False
    renders_equal = False

    for _ in range(runs):
        started = time.perf_counter()
        frames_equal = frames_are_equal(pair.reference, pair.candidate)
        equality_ms = _elapsed_ms(started)
        started = time.perf_counter()
        picture = look._picture(pair.candidate, pair.window_frame, pair.shown, started)
        rendering_ms = _elapsed_ms(started)
        renders_equal = picture.data_url == pair.reference_picture.data_url
        reuse_ms = _reuse_ms(frames_equal, equality_ms, rendering_ms)
        equality_runs_ms.append(equality_ms)
        rendering_runs_ms.append(rendering_ms)
        reuse_runs_ms.append(reuse_ms)

    return _Measurements(frames_equal, renders_equal, equality_runs_ms, rendering_runs_ms, reuse_runs_ms)


def _reuse_ms(frames_equal: bool, equality_ms: float, rendering_ms: float) -> float:
    if frames_equal:
        return equality_ms

    return equality_ms + rendering_ms


def _saved_ms(rendering_ms: float, reuse_ms: float) -> float:
    return rendering_ms - reuse_ms


def _elapsed_ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000.0


def _median(values: list[float]) -> float:
    return round(statistics.median(values), 3)


def _p95(values: list[float]) -> float:
    ordered = sorted(values)
    index = math.ceil(P95_FRACTION * len(ordered)) - 1

    return round(ordered[max(index, 0)], 3)


def main() -> None:
    """Print the frame difference benchmark summary as JSON."""
    print(json.dumps(asdict(run_benchmark()), indent=2))


if __name__ == "__main__":
    main()
