from __future__ import annotations

import base64
import hashlib
import json
import math
import statistics
import time
from dataclasses import asdict, dataclass

from PIL import Image

from benchmark import frames
from runtime import look, pipeline
from runtime.snapshot import Element

SIMULATED_OCR_MS = 65.0
SIMULATED_OCR_SECONDS = SIMULATED_OCR_MS / 1000.0
WARM_UP_RUNS = frames.WARM_UP_RUNS
MEASURED_RUNS = frames.MEASURED_RUNS
P95_FRACTION = frames.P95_FRACTION


@dataclass(frozen=True)
class CaseSummary:
    name: str
    scale: int
    image_width: int
    image_height: int
    picture_width: int
    picture_height: int
    simulated_ocr_ms: float
    frame_p50_ms: float
    frame_p95_ms: float
    sequential_p50_ms: float
    sequential_p95_ms: float
    overlap_p50_ms: float
    overlap_p95_ms: float
    sequential_runs_ms: list[float]
    overlap_runs_ms: list[float]
    sequential_digest: str
    overlap_digest: str
    digests_equal: bool


@dataclass(frozen=True)
class BenchmarkSummary:
    warm_up_runs: int
    measured_runs: int
    simulated_ocr_ms: float
    cases: list[CaseSummary]


@dataclass(frozen=True)
class _Frame:
    whole: Image.Image
    window_frame: list[float]
    shown: Element


@dataclass(frozen=True)
class _PathResult:
    runs_ms: list[float]
    frame_runs_ms: list[float]
    picture_width: int
    picture_height: int
    digest: str


def build_cases() -> list[frames.Case]:
    """Return the whole-window cases at 1x and 2x."""
    return [case for case in frames.build_cases() if case.element_frame == frames.WINDOW_FRAME]


def simulate_ocr() -> bool:
    """Wait the fixed simulated OCR delay and report a passing verification."""
    time.sleep(SIMULATED_OCR_SECONDS)
    return True


def measure_case(
    case: frames.Case,
    warm_up_runs: int = WARM_UP_RUNS,
    runs: int = MEASURED_RUNS,
) -> CaseSummary:
    """Compare sequential and overlapped preparation with simulated OCR for one case."""
    if warm_up_runs < 0:
        raise ValueError("warm_up_runs must not be negative")
    if runs < 1:
        raise ValueError("runs must be at least one")

    frame = _frame_for(case)
    _warm_up(frame, warm_up_runs)
    sequential = _run_sequential(frame, runs)
    overlapped = _run_overlapped(frame, runs)

    return CaseSummary(
        name=case.name,
        scale=case.scale,
        image_width=frame.whole.width,
        image_height=frame.whole.height,
        picture_width=sequential.picture_width,
        picture_height=sequential.picture_height,
        simulated_ocr_ms=SIMULATED_OCR_MS,
        frame_p50_ms=_p50(sequential.frame_runs_ms),
        frame_p95_ms=_p95(sequential.frame_runs_ms),
        sequential_p50_ms=_p50(sequential.runs_ms),
        sequential_p95_ms=_p95(sequential.runs_ms),
        overlap_p50_ms=_p50(overlapped.runs_ms),
        overlap_p95_ms=_p95(overlapped.runs_ms),
        sequential_runs_ms=[round(value, 3) for value in sequential.runs_ms],
        overlap_runs_ms=[round(value, 3) for value in overlapped.runs_ms],
        sequential_digest=sequential.digest,
        overlap_digest=overlapped.digest,
        digests_equal=sequential.digest == overlapped.digest,
    )


def run_benchmark(
    warm_up_runs: int = WARM_UP_RUNS,
    runs: int = MEASURED_RUNS,
) -> BenchmarkSummary:
    """Run every whole-window overlap case and return its timing and parity summary."""
    cases = [measure_case(case, warm_up_runs, runs) for case in build_cases()]
    return BenchmarkSummary(
        warm_up_runs=warm_up_runs,
        measured_runs=runs,
        simulated_ocr_ms=SIMULATED_OCR_MS,
        cases=cases,
    )


def _frame_for(case: frames.Case) -> _Frame:
    return _Frame(
        whole=frames.synthetic_window(case.scale),
        window_frame=list(frames.WINDOW_FRAME),
        shown=frames._shown_element(case),
    )


def _prepare(frame: _Frame) -> tuple[look.Picture, float]:
    started = time.perf_counter()
    picture = look._picture(frame.whole, frame.window_frame, frame.shown, started)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    return picture, elapsed_ms


def _warm_up(frame: _Frame, warm_up_runs: int) -> None:
    for _ in range(warm_up_runs):
        _prepare(frame)
        pipeline.overlap(lambda: _prepare(frame), lambda: True)


def _run_sequential(frame: _Frame, runs: int) -> _PathResult:
    elapsed_runs_ms: list[float] = []
    frame_runs_ms: list[float] = []
    pictures: list[look.Picture] = []
    for _ in range(runs):
        started = time.perf_counter()
        picture, prepare_ms = _prepare(frame)
        simulate_ocr()
        elapsed_runs_ms.append((time.perf_counter() - started) * 1000.0)
        frame_runs_ms.append(prepare_ms)
        pictures.append(picture)

    return _path_result(elapsed_runs_ms, frame_runs_ms, pictures)


def _run_overlapped(frame: _Frame, runs: int) -> _PathResult:
    elapsed_runs_ms: list[float] = []
    frame_runs_ms: list[float] = []
    pictures: list[look.Picture] = []
    for _ in range(runs):
        started = time.perf_counter()
        (picture, prepare_ms), _ = pipeline.overlap(lambda: _prepare(frame), simulate_ocr)
        elapsed_runs_ms.append((time.perf_counter() - started) * 1000.0)
        frame_runs_ms.append(prepare_ms)
        pictures.append(picture)

    return _path_result(elapsed_runs_ms, frame_runs_ms, pictures)


def _path_result(
    elapsed_runs_ms: list[float],
    frame_runs_ms: list[float],
    pictures: list[look.Picture],
) -> _PathResult:
    last = pictures[-1]
    return _PathResult(
        runs_ms=elapsed_runs_ms,
        frame_runs_ms=frame_runs_ms,
        picture_width=last.width,
        picture_height=last.height,
        digest=_digest(last),
    )


def _digest(picture: look.Picture) -> str:
    encoded = base64.b64decode(picture.data_url.split(",", 1)[1])
    return hashlib.sha256(encoded).hexdigest()


def _p50(values: list[float]) -> float:
    return round(statistics.median(values), 3)


def _p95(values: list[float]) -> float:
    ordered = sorted(values)
    index = math.ceil(P95_FRACTION * len(ordered)) - 1
    return round(ordered[max(index, 0)], 3)


def main() -> None:
    """Print the overlap benchmark summary as JSON."""
    print(json.dumps(asdict(run_benchmark()), indent=2))


if __name__ == "__main__":
    main()
