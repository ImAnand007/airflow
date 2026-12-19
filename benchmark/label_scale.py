from __future__ import annotations

import argparse
import json
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from typing import Protocol

from benchmark import label_matrix, paired, retina
from benchmark.retina import SyntheticWindow

FAST_LEVEL = "fast"
SCALE_FACTORS = (2.0, 1.5, 1.0)
BITS_PER_COMPONENT = 8
BYTES_PER_PIXEL = 4


class Scaler(Protocol):
    def __call__(self, image: object, width: int, height: int) -> object:
        """Draw one image at the requested pixel size."""


def scale_image(image: object, width: int, height: int) -> object:
    """Draw a Core Graphics image into an in-memory bitmap of the requested pixel size."""
    if width < 1 or height < 1:
        raise ValueError("width and height must be at least one pixel")

    import Quartz

    context = Quartz.CGBitmapContextCreate(None, width, height, BITS_PER_COMPONENT, width * BYTES_PER_PIXEL,
                                           Quartz.CGColorSpaceCreateDeviceRGB(),
                                           Quartz.kCGImageAlphaNoneSkipFirst | Quartz.kCGBitmapByteOrder32Little)
    if context is None:
        raise RuntimeError("could not create a bitmap context")

    Quartz.CGContextSetInterpolationQuality(context, Quartz.kCGInterpolationHigh)
    Quartz.CGContextDrawImage(context, Quartz.CGRectMake(0, 0, width, height), image)
    scaled = Quartz.CGBitmapContextCreateImage(context)
    if scaled is None:
        raise RuntimeError("could not create a scaled bitmap image")

    return scaled


@dataclass(frozen=True)
class ScaleSetup:
    runs: int = label_matrix.MEASURED_RUNS
    warm_up_runs: int = label_matrix.WARM_UP_RUNS
    window: SyntheticWindow | None = None
    read: label_matrix.Reader = label_matrix.read_text
    scale: Scaler = scale_image


@dataclass(frozen=True)
class ScaleSummary:
    width_pixels: int
    height_pixels: int
    exact_recall: float
    folded_recall: float
    unexpected_tokens: int
    scaling_p50_ms: float
    scaling_p95_ms: float
    ocr_p50_ms: float
    ocr_p95_ms: float
    total_p50_ms: float
    total_p95_ms: float


@dataclass(frozen=True)
class ScaleExperimentSummary:
    measured_runs: int
    warm_up_runs: int
    label_count: int
    source_width: int
    source_height: int
    level: str
    scales: dict[str, ScaleSummary]


def run_scales(setup: ScaleSetup = ScaleSetup()) -> ScaleExperimentSummary:
    """Run the fast OCR scaling experiment on the synthetic label matrix."""
    window = setup.window if setup.window is not None else label_matrix.build_matrix_window()

    return measure_scales(window, setup)


def measure_scales(window: SyntheticWindow, setup: ScaleSetup = ScaleSetup()) -> ScaleExperimentSummary:
    """Measure fast OCR accuracy and latency of each scaled copy of a matrix window."""
    _validate_setup(window, setup)
    scales = {
        _scale_name(factor): _measure_scale(window, setup, factor)
        for factor in SCALE_FACTORS
    }
    source_width = label_matrix.WINDOW_WIDTH_IN_POINTS * retina.SCALE
    source_height = label_matrix.WINDOW_HEIGHT_IN_POINTS * retina.SCALE

    return ScaleExperimentSummary(
        measured_runs=setup.runs,
        warm_up_runs=setup.warm_up_runs,
        label_count=len(window.expected_labels),
        source_width=source_width,
        source_height=source_height,
        level=FAST_LEVEL,
        scales=scales,
    )


def main(argv: Sequence[str] | None = None, *, setup: ScaleSetup | None = None) -> int:
    """Print the label scale experiment summary as concise JSON."""
    parser = _parser()
    options = parser.parse_args(argv)
    if options.runs < 1:
        parser.error("--runs must be at least 1")
    selected = replace(setup if setup is not None else ScaleSetup(), runs=options.runs)
    summary = run_scales(selected)
    print(json.dumps(asdict(summary), ensure_ascii=False))

    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.label_scale",
        description="Measure fast OCR on the synthetic label matrix at native, 1.5x and 1x scale.",
    )
    parser.add_argument("--runs", type=int, default=label_matrix.MEASURED_RUNS, help="measured runs per scale")
    parser.add_argument("--json", action="store_true", help="print the summary as JSON (the default)")

    return parser


def _validate_setup(window: SyntheticWindow, setup: ScaleSetup) -> None:
    if setup.warm_up_runs < 0:
        raise ValueError("warm_up_runs must not be negative")
    if setup.runs < 1:
        raise ValueError("runs must be at least one")
    if not window.expected_labels:
        raise ValueError("expected_labels must not be empty")


def _measure_scale(window: SyntheticWindow, setup: ScaleSetup, factor: float) -> ScaleSummary:
    width, height = _scaled_size(factor)
    _warm_up(window.image, setup, width, height)
    found, scaling_ms, ocr_ms = _run_reads(window.image, setup, width, height)
    evaluation = label_matrix.evaluate_labels(window.expected_labels, found)
    total_ms = [scaling + ocr for scaling, ocr in zip(scaling_ms, ocr_ms, strict=True)]

    return ScaleSummary(
        width_pixels=width,
        height_pixels=height,
        exact_recall=evaluation.exact_recall,
        folded_recall=evaluation.folded_recall,
        unexpected_tokens=evaluation.unexpected_tokens,
        scaling_p50_ms=_percentile(scaling_ms, label_matrix.P50_PERCENT),
        scaling_p95_ms=_percentile(scaling_ms, label_matrix.P95_PERCENT),
        ocr_p50_ms=_percentile(ocr_ms, label_matrix.P50_PERCENT),
        ocr_p95_ms=_percentile(ocr_ms, label_matrix.P95_PERCENT),
        total_p50_ms=_percentile(total_ms, label_matrix.P50_PERCENT),
        total_p95_ms=_percentile(total_ms, label_matrix.P95_PERCENT),
    )


def _warm_up(source: object, setup: ScaleSetup, width: int, height: int) -> None:
    for _ in range(setup.warm_up_runs):
        image = setup.scale(source, width, height)
        _read_fast(setup, image)


def _run_reads(
    source: object, setup: ScaleSetup, width: int, height: int,
) -> tuple[list[tuple[str, list[float]]], list[float], list[float]]:
    scaling_ms: list[float] = []
    ocr_ms: list[float] = []
    found: list[tuple[str, list[float]]] = []
    for _ in range(setup.runs):
        started = time.perf_counter()
        image = setup.scale(source, width, height)
        scaled = time.perf_counter()
        found = _read_fast(setup, image)
        finished = time.perf_counter()
        scaling_ms.append((scaled - started) * 1000.0)
        ocr_ms.append((finished - scaled) * 1000.0)

    return found, scaling_ms, ocr_ms


def _read_fast(setup: ScaleSetup, image: object) -> list[tuple[str, list[float]]]:
    return setup.read(image, label_matrix.LANGUAGES, label_matrix.MIN_CONFIDENCE,
                      label_matrix.MAX_WORDS_PER_LINE, FAST_LEVEL)


def _scale_name(factor: float) -> str:
    return f"{factor:g}x"


def _scaled_size(factor: float) -> tuple[int, int]:
    width = round(label_matrix.WINDOW_WIDTH_IN_POINTS * factor)
    height = round(label_matrix.WINDOW_HEIGHT_IN_POINTS * factor)

    return width, height


def _percentile(values: Sequence[float], percent: float) -> float:
    value = paired.percentile(values, percent)
    if value is None:
        raise ValueError("a percentile needs at least one measurement")

    return value


if __name__ == "__main__":
    raise SystemExit(main())
