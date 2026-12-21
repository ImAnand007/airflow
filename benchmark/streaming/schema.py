from __future__ import annotations

from dataclasses import dataclass

from PIL import Image

TargetBox = tuple[int, int, int, int]


@dataclass(frozen=True)
class Sample:
    milliseconds: int
    image: Image.Image
    target: tuple[int, int, int, int]
    available: bool
    running: bool
    settled: bool

    def __post_init__(self) -> None:
        if self.milliseconds < 0:
            raise ValueError("milliseconds must not be negative")

        left, top, right, bottom = self.target
        if not (0 <= left < right <= self.image.width and 0 <= top < bottom <= self.image.height):
            raise ValueError("target must be a non-empty box inside the image")


@dataclass(frozen=True)
class Scene:
    name: str
    samples: tuple[Sample, ...]

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("scene name must not be empty")
        if not self.samples:
            raise ValueError("scene must contain at least one sample")

        self._validate_timeline()

    def _validate_timeline(self) -> None:
        first = self.samples[0]
        previous_milliseconds = -1
        for sample in self.samples:
            if sample.milliseconds <= previous_milliseconds:
                raise ValueError("samples must be in strictly increasing time order")
            if sample.target != first.target:
                raise ValueError("samples must share one static target box")
            previous_milliseconds = sample.milliseconds


@dataclass(frozen=True)
class SceneMetrics:
    scene: str
    source_frames: int
    observed_frames: int
    transitions: int
    event_recall: int
    event_recall_rate: float | None
    delays_in_ms: tuple[int, ...]
    mean_delay_in_ms: float | None
    max_delay_in_ms: int | None


@dataclass(frozen=True)
class GapMetrics:
    gap_in_ms: int
    source_frames: int
    observed_frames: int
    observed_fraction: float
    transitions: int
    event_recall: int
    event_recall_rate: float | None
    delays_in_ms: tuple[int, ...]
    mean_delay_in_ms: float | None
    max_delay_in_ms: int | None
    scenes: tuple[SceneMetrics, ...]


@dataclass(frozen=True)
class CadenceReport:
    kind: str
    note: str
    seed: int
    gaps: tuple[GapMetrics, ...]
