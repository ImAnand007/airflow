from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from PIL import Image

    from benchmark.regions.fixtures import Change
    from benchmark.regions.geometry import BoxedLabel, Label
    from benchmark.vision_scene import Scene

DEFAULT_RUNS = 24
DEFAULT_WARMUP = 1


class Reader(Protocol):
    def __call__(self, image: object, frame: Sequence[float]) -> list[Label]:
        """Read labels from one synthetic image and point frame with production text scaling."""


@dataclass(frozen=True)
class TrialSetup:
    runs: int = DEFAULT_RUNS
    warm_up_runs: int = DEFAULT_WARMUP
    reader: Reader | None = None


@dataclass(frozen=True)
class RunSetup:
    scene: Scene
    base_two_x: Image.Image
    previous: Sequence[BoxedLabel]
    reader: Reader


@dataclass(frozen=True)
class FrameReading:
    labels: list[BoxedLabel]
    elapsed_ms: float


@dataclass(frozen=True)
class RegionReading:
    labels: list[BoxedLabel]
    region_label_count: int
    elapsed_ms: float


@dataclass(frozen=True)
class MeasuredRun:
    change: Change
    whole: FrameReading
    incremental: RegionReading


@dataclass(frozen=True)
class ScaleSummary:
    scale: int
    image_width: int
    image_height: int
    whole_p50_ms: float
    whole_p95_ms: float
    incremental_p50_ms: float
    incremental_p95_ms: float
    strict_parity_runs: int
    strict_parity_failures: int
    nonempty_full_passes: int
    missing_labels: int
    stale_labels: int
    mispositioned_labels: int
    old_text_retained: int
    max_center_error_points: float
    deleted_runs: int
    deleted_band_output_labels: int
    new_text_runs: int
    new_text_present_in_whole: int
    new_text_present_in_incremental: int
    deleted_runs_with_old_text_retained: int


@dataclass(frozen=True)
class TrialSummary:
    measured_runs: int
    warm_up_runs: int
    center_tolerance_points: float
    scales: dict[str, ScaleSummary]
