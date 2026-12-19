from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass

from benchmark.pointer_models_local import AnswererLoader, LoadOptions, PointerAnswerer
from benchmark.pointer_models_metrics import (
    distance_to_center,
    expected_center,
    is_hit,
    parse_prediction,
    percentile_or_none,
    require_percentile,
)
from benchmark.pointer_models_profiles import PointerProfile, profile_for
from benchmark.pointer_models_scenes import GroundTruthTarget, SyntheticScene
from benchmark.pointer_models_schema import CaseSummary, ModelSpec, ModelSummary

P50_PERCENT = 50.0
P95_PERCENT = 95.0


@dataclass(frozen=True)
class RunEnvironment:
    loader: AnswererLoader
    options: LoadOptions
    runs: int
    warm_up_runs: int


@dataclass(frozen=True)
class CaseOutcome:
    point: tuple[float, float] | None
    is_hit: bool
    distance_pixels: float | None
    elapsed_ms: float


@dataclass(frozen=True)
class ModelCollection:
    spec: ModelSpec
    profile: PointerProfile
    load_ms: float
    cases: tuple[CaseSummary, ...]
    timings_ms: tuple[float, ...]
    distances_pixels: tuple[float, ...]


@dataclass(frozen=True)
class CaseRunner:
    answerer: PointerAnswerer
    profile: PointerProfile
    runs: int

    def warm_up(self, scene: SyntheticScene) -> None:
        """Ask each target of a scene once without recording an outcome."""
        for target in scene.targets:
            self.answerer.ask(scene.image, target.label)

    def run(self, scene: SyntheticScene, target: GroundTruthTarget) -> tuple[CaseOutcome, ...]:
        """Ask one scene target the configured number of times and score each answer."""
        outcomes = []
        scene_size = (scene.width, scene.height)
        for _ in range(self.runs):
            started = time.perf_counter()
            answer = self.answerer.ask(scene.image, target.label)
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            point = parse_prediction(answer, self.profile.grid, scene_size)
            outcomes.append(CaseOutcome(
                point=point,
                is_hit=is_hit(point, target.frame),
                distance_pixels=distance_to_center(point, target.frame),
                elapsed_ms=elapsed_ms,
            ))
        return tuple(outcomes)


def validate_run_counts(runs: object, warm_up_runs: object) -> tuple[int, int]:
    """Return measured and warm-up counts after validating both."""
    if isinstance(runs, bool) or not isinstance(runs, int) or runs < 1:
        raise ValueError("runs must be an integer of at least one and warm_up_runs non-negative")
    if isinstance(warm_up_runs, bool) or not isinstance(warm_up_runs, int) or warm_up_runs < 0:
        raise ValueError("runs must be an integer of at least one and warm_up_runs non-negative")
    return runs, warm_up_runs


def measure_model(spec: ModelSpec, scenes: Sequence[SyntheticScene], environment: RunEnvironment) -> ModelSummary:
    """Load one local model, score every scene target and return its summary."""
    answerer, profile, load_ms = _load_answerer(spec, environment)
    runner = CaseRunner(answerer, profile, environment.runs)
    _warm_up(runner, scenes, environment.warm_up_runs)
    cases, timings, distances = _measure_scenes(runner, scenes)
    collection = ModelCollection(spec, profile, load_ms, cases, timings, distances)
    return _build_model_summary(collection, environment)


def _load_answerer(spec: ModelSpec, environment: RunEnvironment) -> tuple[PointerAnswerer, PointerProfile, float]:
    profile = profile_for(spec.model_id)
    started = time.perf_counter()
    try:
        answerer = environment.loader.load(spec.local_directory, profile, environment.options)
    except (ImportError, OSError, ValueError, RuntimeError) as error:
        raise RuntimeError(
            f"cannot load local pointer model {spec.model_id} from {spec.local_directory}: {error}"
        ) from error
    load_ms = round((time.perf_counter() - started) * 1000.0, 3)
    return answerer, profile, load_ms


def _warm_up(runner: CaseRunner, scenes: Sequence[SyntheticScene], warm_up_runs: int) -> None:
    for _ in range(warm_up_runs):
        for scene in scenes:
            runner.warm_up(scene)


def _measure_scenes(runner: CaseRunner, scenes: Sequence[SyntheticScene]) -> tuple[
    tuple[CaseSummary, ...], tuple[float, ...], tuple[float, ...]
]:
    cases = []
    timings = []
    distances = []
    for scene in scenes:
        for target in scene.targets:
            outcomes = runner.run(scene, target)
            cases.append(_summarize_case(scene.id, target, outcomes))
            timings.extend(outcome.elapsed_ms for outcome in outcomes)
            distances.extend(outcome.distance_pixels for outcome in outcomes if outcome.distance_pixels is not None)
    return tuple(cases), tuple(timings), tuple(distances)


def _summarize_case(scene_id: str, target: GroundTruthTarget, outcomes: Sequence[CaseOutcome]) -> CaseSummary:
    attempts = len(outcomes)
    hits = sum(int(outcome.is_hit) for outcome in outcomes)
    invalid_answers = sum(int(outcome.point is None) for outcome in outcomes)
    timings = tuple(outcome.elapsed_ms for outcome in outcomes)
    last = outcomes[-1]

    return CaseSummary(
        scene_id=scene_id,
        target=target.label,
        expected_frame=target.frame,
        expected_point=expected_center(target.frame),
        attempts=attempts,
        hits=hits,
        invalid_answers=invalid_answers,
        hit_rate=round(hits / attempts, 4),
        last_predicted_point=last.point,
        last_distance_pixels=last.distance_pixels,
        median_ms=require_percentile(timings, P50_PERCENT),
        p95_ms=require_percentile(timings, P95_PERCENT),
    )


def _build_model_summary(collection: ModelCollection, environment: RunEnvironment) -> ModelSummary:
    cases = collection.cases
    attempts = sum(case.attempts for case in cases)
    hits = sum(case.hits for case in cases)
    invalid_answers = sum(case.invalid_answers for case in cases)
    misses = attempts - hits - invalid_answers
    accuracy = round(hits / attempts, 4) if attempts else 0.0

    return ModelSummary(
        model_id=collection.spec.model_id,
        local_directory=str(collection.spec.local_directory),
        is_experimental=collection.profile.is_experimental,
        prompt=collection.profile.prompt,
        grid=collection.profile.grid,
        side=environment.options.side,
        measured_runs=environment.runs,
        warm_up_runs=environment.warm_up_runs,
        load_ms=collection.load_ms,
        case_count=len(cases),
        attempts=attempts,
        hits=hits,
        misses=misses,
        invalid_answers=invalid_answers,
        accuracy=accuracy,
        median_distance_pixels=percentile_or_none(collection.distances_pixels, P50_PERCENT),
        p95_distance_pixels=percentile_or_none(collection.distances_pixels, P95_PERCENT),
        median_ms=require_percentile(collection.timings_ms, P50_PERCENT),
        p95_ms=require_percentile(collection.timings_ms, P95_PERCENT),
        cases=cases,
    )
