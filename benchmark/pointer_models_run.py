from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass

from benchmark.paired import validate_run_options
from benchmark.pointer_models_local import (
    AnswererLoader,
    LoadOptions,
    default_loader,
    require_local_directory,
    validate_load_options,
)
from benchmark.pointer_models_measure import RunEnvironment, measure_model
from benchmark.pointer_models_metrics import compare_hits
from benchmark.pointer_models_profiles import profile_for
from benchmark.pointer_models_scenes import SyntheticScene, build_scenes, validate_scenes
from benchmark.pointer_models_schema import (
    BenchmarkSummary,
    CaseSummary,
    ModelSpec,
    ModelSummary,
    PairSummary,
    SceneInfo,
    TargetInfo,
)

MEASURED_RUNS = 3
WARM_UP_RUNS = 1


@dataclass(frozen=True)
class BenchmarkSetup:
    models: tuple[ModelSpec, ...] = ()
    scenes: tuple[SyntheticScene, ...] | None = None
    runs: int = MEASURED_RUNS
    warm_up_runs: int = WARM_UP_RUNS
    options: LoadOptions = LoadOptions()
    loader: AnswererLoader | None = None


def run_benchmark(setup: BenchmarkSetup = BenchmarkSetup()) -> BenchmarkSummary:
    """Run every named local pointer model on the same paired synthetic scenes.

    Args:
        setup: Models, optional custom scenes, timing counts, load options and loader.

    Returns:
        Per-model accuracy and latency metrics and pairwise case tallies.

    Raises:
        ValueError: If counts, options, directories or scenes are invalid.
        RuntimeError: If a loader is unavailable or a model cannot be loaded.
    """
    runs, warm_up_runs = validate_run_options(setup.runs, setup.warm_up_runs)
    validate_load_options(setup.options)
    models = _validated_models(setup.models)
    scenes = tuple(setup.scenes) if setup.scenes is not None else build_scenes()
    validate_scenes(scenes)
    loader = setup.loader if setup.loader is not None else default_loader()
    environment = RunEnvironment(loader, setup.options, runs, warm_up_runs)
    summaries = tuple(measure_model(spec, scenes, environment) for spec in models)
    models_by_id = {summary.model_id: summary for summary in summaries}
    return BenchmarkSummary(
        measured_runs=runs,
        warm_up_runs=warm_up_runs,
        side=setup.options.side,
        max_new_tokens=setup.options.max_new_tokens,
        device=setup.options.device,
        scene_count=len(scenes),
        case_count=sum(len(scene.targets) for scene in scenes),
        scenes=tuple(_scene_info(scene) for scene in scenes),
        models=models_by_id,
        pairs=_compare_models(summaries),
    )


def _validated_models(models: Sequence[ModelSpec]) -> tuple[ModelSpec, ...]:
    if not models:
        raise ValueError("at least one explicit local model directory is required")
    seen = set()
    validated = []
    for spec in models:
        profile_for(spec.model_id)
        if spec.model_id in seen:
            raise ValueError(f"duplicate model {spec.model_id!r}")
        seen.add(spec.model_id)
        directory = require_local_directory(spec.local_directory)
        validated.append(ModelSpec(spec.model_id, directory))
    return tuple(validated)


def _compare_models(summaries: Sequence[ModelSummary]) -> tuple[PairSummary, ...]:
    pairs = []
    for left, right in itertools.combinations(summaries, 2):
        tally = compare_hits(_hits_by_case(left.cases), _hits_by_case(right.cases))
        pairs.append(PairSummary(
            left=left.model_id,
            right=right.model_id,
            wins=tally.wins,
            losses=tally.losses,
            ties=tally.ties,
            case_count=len(left.cases),
        ))
    return tuple(pairs)


def _hits_by_case(cases: Sequence[CaseSummary]) -> dict[tuple[str, str], int]:
    return {(case.scene_id, case.target): case.hits for case in cases}


def _scene_info(scene: SyntheticScene) -> SceneInfo:
    return SceneInfo(
        id=scene.id,
        pair_id=scene.pair_id,
        variant=scene.variant,
        width=scene.width,
        height=scene.height,
        targets=tuple(TargetInfo(target.label, target.frame) for target in scene.targets),
    )
