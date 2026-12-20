from __future__ import annotations

import math
import statistics
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

from .encode import DEFAULT_THUMBNAIL_LONGEST_EDGE, encode_frame, grayscale_thumbnail
from .gate import ChangeGate
from .policy import policy_for
from .schema import FramePolicy, Thumbnail

if TYPE_CHECKING:
    from PIL import Image, ImageDraw

WINDOW_SIZES = ((1512, 982), (3024, 1964))
MEASURED_RUNS = 50
WARM_UP_RUNS = 3
P95_FRACTION = 0.95
TILE_SIZE = 128


@dataclass(frozen=True)
class StageTiming:
    name: str
    median_in_ms: float
    p95_in_ms: float


@dataclass(frozen=True)
class ImageTiming:
    width: int
    height: int
    stages: tuple[StageTiming, ...]


@dataclass(frozen=True)
class _Run:
    thumbnail_in_ms: float
    gate_in_ms: float
    encode_in_ms: float
    total_in_ms: float


def measure_all(runs: int = MEASURED_RUNS) -> tuple[ImageTiming, ...]:
    """Time the picture pipeline for every synthetic window size."""
    policy = policy_for()
    return tuple(measure_image(width, height, policy, runs) for width, height in WINDOW_SIZES)


def measure_image(width: int, height: int, policy: FramePolicy, runs: int = MEASURED_RUNS) -> ImageTiming:
    """Time the thumbnail, gate, encode and total of the pipeline for one window size.

    Args:
        width: The synthetic window width in pixels.
        height: The synthetic window height in pixels.
        policy: The frame policy to encode with.
        runs: How many measured runs, after a warm-up.

    Returns:
        The median and p95 milliseconds of each stage.
    """
    if runs < 1:
        raise ValueError("the benchmark measures at least one run")
    image = synthetic_window(width, height)
    other = grayscale_thumbnail(synthetic_window(width, height, seed=1), DEFAULT_THUMBNAIL_LONGEST_EDGE, 0.0)
    samples = [_run_once(image, policy, other) for _ in range(WARM_UP_RUNS + runs)][WARM_UP_RUNS:]
    return ImageTiming(width, height, _stage_timings(samples))


def _run_once(image: Image.Image, policy: FramePolicy, other: Thumbnail) -> _Run:
    gate = ChangeGate(policy)
    gate.decide(other)
    started = time.perf_counter()
    thumbnail = grayscale_thumbnail(image, DEFAULT_THUMBNAIL_LONGEST_EDGE, started)
    after_thumbnail = time.perf_counter()
    gate.decide(thumbnail)
    after_gate = time.perf_counter()
    encode_frame(image, policy, thumbnail)
    after_encode = time.perf_counter()
    return _Run((after_thumbnail - started) * 1e3, (after_gate - after_thumbnail) * 1e3,
                (after_encode - after_gate) * 1e3, (after_encode - started) * 1e3)


def _stage_timings(samples: list[_Run]) -> tuple[StageTiming, ...]:
    return (
        _timing("thumbnail", [sample.thumbnail_in_ms for sample in samples]),
        _timing("gate", [sample.gate_in_ms for sample in samples]),
        _timing("encode", [sample.encode_in_ms for sample in samples]),
        _timing("total", [sample.total_in_ms for sample in samples]),
    )


def _timing(name: str, values: list[float]) -> StageTiming:
    return StageTiming(name, round(statistics.median(values), 3), round(p95(values), 3))


def p95(values: list[float]) -> float:
    """The 95th percentile of a sample, the nearest-rank value from the top."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(P95_FRACTION * len(ordered)) - 1)]


def synthetic_window(width: int, height: int, seed: int = 0) -> Image.Image:
    """A deterministic window-like picture, built from one tile so making it is cheap."""
    from PIL import Image, ImageDraw

    image = _tile(seed).resize((width, height), Image.Resampling.NEAREST)
    _draw_bands(ImageDraw.Draw(image), width, height, seed)
    return image


@lru_cache(maxsize=4)
def _tile(seed: int) -> Image.Image:
    from PIL import Image

    encoded = bytearray()
    for down in range(TILE_SIZE):
        for across in range(TILE_SIZE):
            encoded.extend(((across * 7 + down * 13 + seed) % 256, (across * 17 + down * 3) % 256,
                            (across * 5 + down * 11 + seed * 2) % 256))

    return Image.frombytes("RGB", (TILE_SIZE, TILE_SIZE), bytes(encoded))


def _draw_bands(pen: ImageDraw.ImageDraw, width: int, height: int, seed: int) -> None:
    for index in range(20):
        left = (index * 173 + seed) % max(1, width - 180)
        top = (index * 97 + seed) % max(1, height - 120)
        color = ((index * 53) % 256, (index * 97) % 256, (index * 29) % 256)
        pen.rectangle([left, top, left + 180, top + 120], outline=color, width=2)

    for index in range(10):
        across = (index * 211 + seed) % width
        color = ((index * 41) % 256, (index * 67) % 256, (index * 83) % 256)
        pen.line([(across, 0), (width - across, height)], fill=color, width=1)


def render_table(timings: tuple[ImageTiming, ...]) -> str:
    """A table of the median and p95 milliseconds of every stage and size."""
    lines = [f"{'size':<12}{'stage':<12}{'median_ms':>12}{'p95_ms':>12}"]
    for timing in timings:
        size = f"{timing.width}x{timing.height}"
        for stage in timing.stages:
            lines.append(f"{size:<12}{stage.name:<12}{stage.median_in_ms:>12.3f}{stage.p95_in_ms:>12.3f}")

    return "\n".join(lines)
