from __future__ import annotations

import argparse
import json
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from typing import Protocol

from benchmark import frames, paired
from benchmark.retina import SCALE, SyntheticWindow, build_window
from runtime import look, pipeline, surface
from runtime.axtree import Element
from runtime.host.recognition import read_text

LANGUAGES = ("es-ES", "en-US")
MIN_CONFIDENCE = 0.4
MAX_WORDS_PER_LINE = 8
WARM_UP_RUNS = 1
MEASURED_RUNS = 10
P50_PERCENT = 50.0
P95_PERCENT = 95.0


class Recognizer(Protocol):
    def __call__(self, image: object) -> list[tuple[str, list[float]]]:
        """Read labels and boxes from one window image."""


class Preparer(Protocol):
    def __call__(self, image: object, window_frame: list[float], shown: Element) -> tuple[look.Picture, float]:
        """Render the production picture for a window and report its preparation milliseconds."""


def recognize_text(image: object) -> list[tuple[str, list[float]]]:
    """Read text from a synthetic window with this Mac's local Vision recogniser."""
    return read_text(image, LANGUAGES, MIN_CONFIDENCE, MAX_WORDS_PER_LINE)


def prepare_picture(image: object, window_frame: list[float], shown: Element) -> tuple[look.Picture, float]:
    """Render one picture through production look._picture and report its milliseconds."""
    started = time.perf_counter()
    picture = look._picture(image, window_frame, shown, started)
    elapsed_ms = (time.perf_counter() - started) * 1000.0

    return picture, elapsed_ms


@dataclass(frozen=True)
class BenchmarkSetup:
    runs: int = MEASURED_RUNS
    warm_up_runs: int = WARM_UP_RUNS
    window: SyntheticWindow | None = None
    recognize: Recognizer = recognize_text
    prepare: Preparer = prepare_picture


@dataclass(frozen=True)
class BenchmarkSummary:
    warm_up_runs: int
    measured_runs: int
    scale: int
    image_width: int
    image_height: int
    picture_width: int
    picture_height: int
    languages: tuple[str, ...]
    expected_labels: tuple[str, ...]
    recognized_labels: tuple[str, ...]
    missing_labels: tuple[str, ...]
    expected_label_count: int
    matched_label_count: int
    label_accuracy: float
    sequential_p50_ms: float
    sequential_p95_ms: float
    parallel_p50_ms: float
    parallel_p95_ms: float
    ocr_p50_ms: float
    ocr_p95_ms: float
    picture_preparation_p50_ms: float
    picture_preparation_p95_ms: float
    sequential_digest: str
    parallel_digest: str
    digests_equal: bool


@dataclass(frozen=True)
class _PathResult:
    total_runs_ms: list[float]
    ocr_runs_ms: list[float]
    picture_runs_ms: list[float]
    recognized: list[tuple[str, list[float]]]
    digest: str
    picture_width: int
    picture_height: int


def run_benchmark(setup: BenchmarkSetup = BenchmarkSetup()) -> BenchmarkSummary:
    """Run the synthetic macOS Vision and picture preparation benchmark."""
    window = setup.window if setup.window is not None else build_window()

    return measure_window(window, setup)


def measure_window(window: SyntheticWindow, setup: BenchmarkSetup = BenchmarkSetup()) -> BenchmarkSummary:
    """Measure sequential and overlapped OCR and picture preparation for one window."""
    _validate_setup(window, setup)
    window_frame = list(frames.WINDOW_FRAME)
    shown = _shown_window(window_frame)
    _warm_up(window.image, window_frame, shown, setup)
    sequential = _run_sequential(window.image, window_frame, shown, setup)
    overlapped = _run_parallel(window.image, window_frame, shown, setup)
    expected = window.expected_labels
    recognized = _unique_labels(sequential.recognized)
    missing = _missing_labels(expected, recognized)
    matched = len(expected) - len(missing)
    accuracy = round(matched / len(expected), 4)

    return BenchmarkSummary(
        warm_up_runs=setup.warm_up_runs,
        measured_runs=setup.runs,
        scale=SCALE,
        image_width=frames.WINDOW_WIDTH_IN_POINTS * SCALE,
        image_height=frames.WINDOW_HEIGHT_IN_POINTS * SCALE,
        picture_width=sequential.picture_width,
        picture_height=sequential.picture_height,
        languages=LANGUAGES,
        expected_labels=expected,
        recognized_labels=tuple(recognized),
        missing_labels=missing,
        expected_label_count=len(expected),
        matched_label_count=matched,
        label_accuracy=accuracy,
        sequential_p50_ms=_percentile(sequential.total_runs_ms, P50_PERCENT),
        sequential_p95_ms=_percentile(sequential.total_runs_ms, P95_PERCENT),
        parallel_p50_ms=_percentile(overlapped.total_runs_ms, P50_PERCENT),
        parallel_p95_ms=_percentile(overlapped.total_runs_ms, P95_PERCENT),
        ocr_p50_ms=_percentile(sequential.ocr_runs_ms, P50_PERCENT),
        ocr_p95_ms=_percentile(sequential.ocr_runs_ms, P95_PERCENT),
        picture_preparation_p50_ms=_percentile(sequential.picture_runs_ms, P50_PERCENT),
        picture_preparation_p95_ms=_percentile(sequential.picture_runs_ms, P95_PERCENT),
        sequential_digest=sequential.digest,
        parallel_digest=overlapped.digest,
        digests_equal=sequential.digest == overlapped.digest,
    )


def main(argv: Sequence[str] | None = None, *, setup: BenchmarkSetup | None = None) -> int:
    """Print the benchmark summary as JSON with --json or as short text lines."""
    parser = _parser()
    options = parser.parse_args(argv)
    if options.runs < 1:
        parser.error("--runs must be at least 1")
    selected = replace(setup if setup is not None else BenchmarkSetup(), runs=options.runs)
    summary = run_benchmark(selected)
    if options.json:
        print(json.dumps(asdict(summary), ensure_ascii=False, indent=2))
    else:
        _print_summary(summary)

    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.macos_vision",
        description="Measure local macOS Vision OCR and picture preparation on a synthetic Retina window.",
    )
    parser.add_argument("--runs", type=int, default=MEASURED_RUNS, help="measured runs after warm-up")
    parser.add_argument("--json", action="store_true", help="print the summary as JSON")

    return parser


def _print_summary(summary: BenchmarkSummary) -> None:
    print(f"synthetic {summary.image_width}x{summary.image_height} window, {summary.measured_runs} runs "
          f"after {summary.warm_up_runs} warm-up")
    print(f"labels {summary.matched_label_count}/{summary.expected_label_count} ({summary.label_accuracy:.0%})")
    print(f"sequential p50 {summary.sequential_p50_ms:.1f} ms   p95 {summary.sequential_p95_ms:.1f} ms")
    print(f"parallel   p50 {summary.parallel_p50_ms:.1f} ms   p95 {summary.parallel_p95_ms:.1f} ms")
    print(f"ocr        p50 {summary.ocr_p50_ms:.1f} ms   p95 {summary.ocr_p95_ms:.1f} ms")
    print(f"picture    p50 {summary.picture_preparation_p50_ms:.1f} ms   "
          f"p95 {summary.picture_preparation_p95_ms:.1f} ms")
    print(f"image digests equal: {summary.digests_equal}")


def _validate_setup(window: SyntheticWindow, setup: BenchmarkSetup) -> None:
    if setup.warm_up_runs < 0:
        raise ValueError("warm_up_runs must not be negative")
    if setup.runs < 1:
        raise ValueError("runs must be at least one")
    if not window.expected_labels:
        raise ValueError("expected_labels must not be empty")


def _shown_window(window_frame: list[float]) -> Element:
    return Element(id=1, role=look.WINDOW_ROLE, kind=surface.SURFACE_KIND, label=surface.window_label(window_frame),
                   frame=list(window_frame), seen=True)


def _warm_up(image: object, window_frame: list[float], shown: Element, setup: BenchmarkSetup) -> None:
    for _ in range(setup.warm_up_runs):
        pipeline.overlap(
            lambda: setup.prepare(image, window_frame, shown),
            lambda: setup.recognize(image),
        )


def _run_sequential(image: object, window_frame: list[float], shown: Element, setup: BenchmarkSetup) -> _PathResult:
    total_runs_ms: list[float] = []
    ocr_runs_ms: list[float] = []
    picture_runs_ms: list[float] = []
    recognized: list[tuple[str, list[float]]] = []
    digest = ""
    picture_width = picture_height = 0
    for _ in range(setup.runs):
        started = time.perf_counter()
        picture, picture_ms = setup.prepare(image, window_frame, shown)
        recognized, ocr_ms = _timed_recognize(image, setup.recognize)
        total_runs_ms.append((time.perf_counter() - started) * 1000.0)
        ocr_runs_ms.append(ocr_ms)
        picture_runs_ms.append(picture_ms)
        digest = _picture_digest(picture)
        picture_width, picture_height = picture.width, picture.height

    return _PathResult(total_runs_ms, ocr_runs_ms, picture_runs_ms, recognized, digest, picture_width, picture_height)


def _run_parallel(image: object, window_frame: list[float], shown: Element, setup: BenchmarkSetup) -> _PathResult:
    total_runs_ms: list[float] = []
    ocr_runs_ms: list[float] = []
    picture_runs_ms: list[float] = []
    recognized: list[tuple[str, list[float]]] = []
    digest = ""
    picture_width = picture_height = 0
    for _ in range(setup.runs):
        started = time.perf_counter()
        (picture, picture_ms), (recognized, ocr_ms) = pipeline.overlap(
            lambda: setup.prepare(image, window_frame, shown),
            lambda: _timed_recognize(image, setup.recognize),
        )
        total_runs_ms.append((time.perf_counter() - started) * 1000.0)
        ocr_runs_ms.append(ocr_ms)
        picture_runs_ms.append(picture_ms)
        digest = _picture_digest(picture)
        picture_width, picture_height = picture.width, picture.height

    return _PathResult(total_runs_ms, ocr_runs_ms, picture_runs_ms, recognized, digest, picture_width, picture_height)


def _timed_recognize(image: object, recognize: Recognizer) -> tuple[list[tuple[str, list[float]]], float]:
    started = time.perf_counter()
    found = recognize(image)
    elapsed_ms = (time.perf_counter() - started) * 1000.0

    return found, elapsed_ms


def _picture_digest(picture: look.Picture) -> str:
    return frames._digest(picture.data_url)[1]


def _unique_labels(found: Sequence[tuple[str, list[float]]]) -> list[str]:
    labels = (text.strip() for text, _ in found)

    return list(dict.fromkeys(label for label in labels if label))


def _missing_labels(expected: tuple[str, ...], recognized: Sequence[str]) -> tuple[str, ...]:
    recognized_set = set(recognized)

    return tuple(label for label in expected if label not in recognized_set)


def _percentile(values: Sequence[float], percent: float) -> float:
    value = paired.percentile(values, percent)
    if value is None:
        raise ValueError("a percentile needs at least one measurement")

    return value


if __name__ == "__main__":
    raise SystemExit(main())
