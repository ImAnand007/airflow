from __future__ import annotations

import base64
import hashlib
import json
import math
import statistics
import time
from dataclasses import asdict, dataclass

from PIL import Image, ImageDraw

from runtime import look, surface
from runtime.snapshot import Element

WINDOW_WIDTH_IN_POINTS = 1512
WINDOW_HEIGHT_IN_POINTS = 982
WINDOW_FRAME = (0.0, 0.0, float(WINDOW_WIDTH_IN_POINTS), float(WINDOW_HEIGHT_IN_POINTS))
SURFACE_FRAME = (120.0, 100.0, 1000.0, 600.0)
SCALES = (1, 2)
WARM_UP_RUNS = 3
MEASURED_RUNS = 20
TILE_SIZE = 128
P95_FRACTION = 0.95


@dataclass(frozen=True)
class Case:
    name: str
    scale: int
    element_frame: tuple[float, float, float, float]


@dataclass(frozen=True)
class CaseSummary:
    name: str
    scale: int
    element_frame: tuple[float, float, float, float]
    image_width: int
    image_height: int
    picture_width: int
    picture_height: int
    size_bytes: int
    digest: str
    median_ms: float
    p95_ms: float
    runs_ms: list[float]


@dataclass(frozen=True)
class BenchmarkSummary:
    warm_up_runs: int
    measured_runs: int
    cases: list[CaseSummary]


def build_cases() -> list[Case]:
    """Return the whole-window and surface-crop cases at 1x and 2x."""
    cases = []
    for scale in SCALES:
        cases.append(Case(f"window-{scale}x", scale, WINDOW_FRAME))
        cases.append(Case(f"surface-{scale}x", scale, SURFACE_FRAME))

    return cases


def synthetic_window(scale: int) -> Image.Image:
    """Build a deterministic synthetic window image at the requested scale."""
    width, height = WINDOW_WIDTH_IN_POINTS * scale, WINDOW_HEIGHT_IN_POINTS * scale
    image = _synthetic_tile().resize((width, height), Image.Resampling.NEAREST)
    _draw_bands(ImageDraw.Draw(image), scale, width, height)

    return image


def measure_case(case: Case, warm_up_runs: int = WARM_UP_RUNS, runs: int = MEASURED_RUNS) -> CaseSummary:
    """Time look._picture for one synthetic case after its warm-up runs."""
    if warm_up_runs < 0:
        raise ValueError("warm_up_runs must not be negative")
    if runs < 1:
        raise ValueError("runs must be at least one")

    whole = synthetic_window(case.scale)
    window_frame = list(WINDOW_FRAME)
    shown = _shown_element(case)
    for _ in range(warm_up_runs):
        look._picture(whole, window_frame, shown, time.perf_counter())

    timings_ms = []
    pictures = []
    for _ in range(runs):
        started = time.perf_counter()
        picture = look._picture(whole, window_frame, shown, started)
        timings_ms.append((time.perf_counter() - started) * 1000.0)
        pictures.append(picture)

    size_bytes, digest = _digest(pictures[-1].data_url)
    return CaseSummary(
        name=case.name,
        scale=case.scale,
        element_frame=case.element_frame,
        image_width=whole.width,
        image_height=whole.height,
        picture_width=pictures[-1].width,
        picture_height=pictures[-1].height,
        size_bytes=size_bytes,
        digest=digest,
        median_ms=round(statistics.median(timings_ms), 3),
        p95_ms=round(_p95(timings_ms), 3),
        runs_ms=[round(elapsed, 3) for elapsed in timings_ms],
    )


def run_benchmark(warm_up_runs: int = WARM_UP_RUNS, runs: int = MEASURED_RUNS) -> BenchmarkSummary:
    """Run every synthetic case and return its timing and parity summary."""
    cases = [measure_case(case, warm_up_runs, runs) for case in build_cases()]
    return BenchmarkSummary(warm_up_runs=warm_up_runs, measured_runs=runs, cases=cases)


def _synthetic_tile() -> Image.Image:
    encoded = bytearray()
    for down in range(TILE_SIZE):
        for across in range(TILE_SIZE):
            encoded.extend((
                (across * 7 + down * 13) % 256,
                (across * 17 + down * 3) % 256,
                (across * 5 + down * 11) % 256,
            ))

    return Image.frombytes("RGB", (TILE_SIZE, TILE_SIZE), bytes(encoded))


def _draw_bands(pen: ImageDraw.ImageDraw, scale: int, width: int, height: int) -> None:
    for index in range(20):
        left = (index * 173) % (WINDOW_WIDTH_IN_POINTS - 180)
        top = (index * 97) % (WINDOW_HEIGHT_IN_POINTS - 120)
        box = [left * scale, top * scale, (left + 180) * scale, (top + 120) * scale]
        color = ((index * 53) % 256, (index * 97) % 256, (index * 29) % 256)
        pen.rectangle(box, outline=color, width=max(1, 2 * scale))

    for index in range(10):
        across = (index * 211) % width
        color = ((index * 41) % 256, (index * 67) % 256, (index * 83) % 256)
        pen.line([(across, 0), (width - across, height)], fill=color, width=scale)


def _shown_element(case: Case) -> Element:
    frame = list(case.element_frame)
    is_window = case.element_frame == WINDOW_FRAME
    role = "AXWindow" if is_window else "AXImage"
    label = surface.window_label(frame) if is_window else surface.surface_label(frame)
    return Element(id=1, role=role, kind=surface.SURFACE_KIND, label=label, frame=frame, seen=True)


def _digest(data_url: str) -> tuple[int, str]:
    encoded = base64.b64decode(data_url.split(",", 1)[1])
    return len(encoded), hashlib.sha256(encoded).hexdigest()


def _p95(values: list[float]) -> float:
    ordered = sorted(values)
    index = math.ceil(P95_FRACTION * len(ordered)) - 1
    return ordered[max(index, 0)]


def main() -> None:
    """Print the benchmark summary as JSON."""
    print(json.dumps(asdict(run_benchmark()), indent=2))


if __name__ == "__main__":
    main()
