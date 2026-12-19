from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

Frame = tuple[float, float, float, float]
Point = tuple[float, float]


@dataclass(frozen=True)
class TargetInfo:
    label: str
    frame: Frame


@dataclass(frozen=True)
class SceneInfo:
    id: str
    pair_id: str
    variant: str
    width: int
    height: int
    targets: tuple[TargetInfo, ...]


@dataclass(frozen=True)
class ModelSpec:
    model_id: str
    local_directory: Path


@dataclass(frozen=True)
class CaseSummary:
    scene_id: str
    target: str
    expected_frame: Frame
    expected_point: Point
    attempts: int
    hits: int
    invalid_answers: int
    hit_rate: float
    last_predicted_point: Point | None
    last_distance_pixels: float | None
    median_ms: float
    p95_ms: float


@dataclass(frozen=True)
class ModelSummary:
    model_id: str
    local_directory: str
    is_experimental: bool
    prompt: str
    grid: tuple[float, float]
    side: int
    measured_runs: int
    warm_up_runs: int
    load_ms: float
    case_count: int
    attempts: int
    hits: int
    misses: int
    invalid_answers: int
    accuracy: float
    median_distance_pixels: float | None
    p95_distance_pixels: float | None
    median_ms: float
    p95_ms: float
    cases: tuple[CaseSummary, ...]


@dataclass(frozen=True)
class PairSummary:
    left: str
    right: str
    wins: int
    losses: int
    ties: int
    case_count: int


@dataclass(frozen=True)
class BenchmarkSummary:
    measured_runs: int
    warm_up_runs: int
    side: int
    max_new_tokens: int
    device: str
    scene_count: int
    case_count: int
    scenes: tuple[SceneInfo, ...]
    models: dict[str, ModelSummary]
    pairs: tuple[PairSummary, ...]
