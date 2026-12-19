from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from benchmark import pointer_models as pointer_models_cli
from benchmark import pointer_models_metrics as metrics
from benchmark import pointer_models_run as run
from benchmark import pointer_models_scenes as scenes_module
from benchmark.pointer_models_local import LoadOptions
from benchmark.pointer_models_profiles import PROFILES, PointerProfile, profile_for
from benchmark.pointer_models_schema import ModelSpec
from benchmark.pointer_models_scenes import GroundTruthTarget, SyntheticScene, build_scenes, validate_scenes

MODEL_A = "inclusionAI/UI-Venus-1.5-2B"
MODEL_B = "Hcompany/Holo-3.1-0.8B"
EXPERIMENTAL = "Hcompany/Holo-3.1-4B"


def small_scene() -> SyntheticScene:
    image = Image.new("RGB", (100, 100), (255, 255, 255))
    pen = ImageDraw.Draw(image)
    pen.rectangle((10, 10, 30, 30), fill=(200, 0, 0))
    pen.rectangle((60, 60, 80, 80), fill=(0, 0, 200))
    return SyntheticScene(
        id="small-base",
        pair_id="small",
        variant="base",
        image=image,
        width=100,
        height=100,
        targets=(
            GroundTruthTarget("Save", (10.0, 10.0, 20.0, 20.0)),
            GroundTruthTarget("Search", (60.0, 60.0, 20.0, 20.0)),
        ),
    )


CORRECT_SAVE = '{"x": 200, "y": 200}'
CORRECT_SEARCH = '{"x": 700, "y": 700}'
WRONG_SEARCH = '{"x": 0, "y": 0}'


class FakeAnswerer:
    def __init__(self, answers: dict[str, tuple[str, ...]]) -> None:
        self.answers = answers
        self.calls: list[tuple[object, str]] = []
        self.counts: dict[str, int] = {}

    def ask(self, picture: Image.Image, target: str) -> str:
        self.calls.append((picture, target))
        count = self.counts.get(target, 0)
        self.counts[target] = count + 1
        values = self.answers.get(target, ("not a point",))
        return values[count % len(values)]


class FakeLoader:
    def __init__(self, answerers: dict[Path, FakeAnswerer]) -> None:
        self.answerers = answerers
        self.loads: list[tuple[Path, PointerProfile, LoadOptions]] = []

    def load(self, directory: Path, profile: PointerProfile, options: LoadOptions) -> FakeAnswerer:
        self.loads.append((directory, profile, options))
        return self.answerers[directory]


class FailingLoader:
    def __init__(self) -> None:
        self.loads: list[Path] = []

    def load(self, directory: Path, profile: PointerProfile, options: LoadOptions) -> FakeAnswerer:
        self.loads.append(directory)
        raise OSError("missing weights")


def model_directories(tmp_path: Path) -> tuple[Path, Path]:
    first = tmp_path / "model-a"
    second = tmp_path / "model-b"
    first.mkdir()
    second.mkdir()
    return first.resolve(), second.resolve()


def test_profiles_include_known_and_explicit_experimental_offline_choices() -> None:
    known = {"inclusionAI/UI-Venus-1.5-2B", "Hcompany/Holo-3.1-0.8B"}
    experimental = {"Hcompany/Holo-3.1-4B", "Hcompany/Holo-3.1-9B"}

    assert set(PROFILES) == known | experimental
    assert all(not PROFILES[model_id].is_experimental for model_id in known)
    assert all(PROFILES[model_id].is_experimental for model_id in experimental)
    assert all(profile.grid == (1000.0, 1000.0) and "{target}" in profile.prompt for profile in PROFILES.values())
    assert profile_for(EXPERIMENTAL) is PROFILES[EXPERIMENTAL]
    with pytest.raises(ValueError):
        profile_for("unknown/model")


def test_paired_synthetic_scenes_mirror_layouts_and_keep_targets_inside() -> None:
    scenes = build_scenes()
    validate_scenes(scenes)

    assert len(scenes) == 6
    assert len({scene.pair_id for scene in scenes}) == 3
    for pair_id in {scene.pair_id for scene in scenes}:
        pair = [scene for scene in scenes if scene.pair_id == pair_id]
        assert [scene.variant for scene in pair] == ["base", "mirror"]
        assert pair[0].targets[0].label == pair[1].targets[0].label
        assert pair[0].targets[0].frame != pair[1].targets[0].frame
    for scene in scenes:
        assert scene.image.mode == "RGB" and scene.image.size == (scene.width, scene.height)
        assert scene.targets
    rebuilt = build_scenes()
    assert [scene.targets for scene in rebuilt] == [scene.targets for scene in scenes]
    assert rebuilt[0].image.tobytes() == scenes[0].image.tobytes()


def test_validate_scenes_rejects_duplicate_ids_and_outside_targets() -> None:
    scene = small_scene()
    duplicate = replace(scene, id=scene.id)
    outside = replace(scene, targets=(GroundTruthTarget("Save", (90.0, 10.0, 20.0, 20.0)),))
    wrong_mode = replace(scene, image=Image.new("RGBA", (100, 100)))

    for invalid in ([], [scene, duplicate], [outside], [wrong_mode]):
        with pytest.raises(ValueError):
            validate_scenes(invalid)


def test_parse_prediction_maps_grid_to_scene_pixels_and_rejects_bad_answers() -> None:
    grid = (1000.0, 1000.0)

    assert metrics.parse_prediction('{"x": 200, "y": 300}', grid, (100, 100)) == (20.0, 30.0)
    assert metrics.parse_prediction("[100, 100, 300, 300]", grid, (100, 100)) == (20.0, 20.0)
    assert metrics.parse_prediction("not a point", grid, (100, 100)) is None
    assert metrics.parse_prediction('{"x": 1001, "y": 2}', grid, (100, 100)) is None
    assert metrics.parse_prediction(None, grid, (100, 100)) is None


def test_scoring_hits_inside_frame_includes_edges_and_reports_center_distance() -> None:
    frame = (10.0, 10.0, 20.0, 20.0)

    assert metrics.expected_center(frame) == (20.0, 20.0)
    assert metrics.is_hit((10.0, 10.0), frame)
    assert metrics.is_hit((30.0, 30.0), frame)
    assert not metrics.is_hit((30.1, 30.0), frame)
    assert not metrics.is_hit(None, frame)
    assert metrics.distance_to_center((20.0, 30.0), frame) == 10.0
    assert metrics.distance_to_center(None, frame) is None


def test_compare_hits_counts_wins_losses_ties_and_rejects_different_cases() -> None:
    tally = metrics.compare_hits({("s", "a"): 2, ("s", "b"): 0}, {("s", "a"): 1, ("s", "b"): 1})

    assert (tally.wins, tally.losses, tally.ties) == (1, 1, 0)
    with pytest.raises(ValueError):
        metrics.compare_hits({("s", "a"): 1}, {("s", "b"): 1})


def test_run_benchmark_scores_models_and_reports_paired_tallies(tmp_path: Path) -> None:
    first, second = model_directories(tmp_path)
    loader = FakeLoader({
        first: FakeAnswerer({"Save": (CORRECT_SAVE,), "Search": (CORRECT_SEARCH,)}),
        second: FakeAnswerer({"Save": (CORRECT_SAVE,), "Search": (WRONG_SEARCH,)}),
    })
    setup = run.BenchmarkSetup(
        models=(ModelSpec(MODEL_A, first), ModelSpec(MODEL_B, second)),
        scenes=(small_scene(),),
        runs=2,
        warm_up_runs=1,
        loader=loader,
    )

    summary = run.run_benchmark(setup)

    assert (summary.measured_runs, summary.warm_up_runs) == (2, 1)
    assert (summary.scene_count, summary.case_count) == (1, 2)
    left, right = summary.models[MODEL_A], summary.models[MODEL_B]
    assert (left.attempts, left.hits, left.misses, left.invalid_answers, left.accuracy) == (4, 4, 0, 0, 1.0)
    assert (right.attempts, right.hits, right.misses, right.invalid_answers, right.accuracy) == (4, 2, 2, 0, 0.5)
    assert left.median_ms >= 0 and left.p95_ms >= left.median_ms
    assert left.local_directory == str(first)
    assert left.cases[0].scene_id == "small-base" and left.cases[0].expected_point == (20.0, 20.0)
    assert len(summary.pairs) == 1
    pair = summary.pairs[0]
    assert (pair.left, pair.right) == (MODEL_A, MODEL_B)
    assert (pair.wins, pair.losses, pair.ties, pair.case_count) == (1, 0, 1, 2)
    assert [load[0] for load in loader.loads] == [first, second]
    assert [load[1].model_id for load in loader.loads] == [MODEL_A, MODEL_B]
    assert all(load[2] == LoadOptions() for load in loader.loads)
    assert len(loader.answerers[first].calls) == 2 + 4
    assert len(loader.answerers[second].calls) == 2 + 4


def test_invalid_answers_are_counted_and_experimental_models_are_flagged(tmp_path: Path) -> None:
    directory = tmp_path / "experimental"
    directory.mkdir()
    directory = directory.resolve()
    loader = FakeLoader({
        directory: FakeAnswerer({"Save": (CORRECT_SAVE,), "Search": ("not a point",)}),
    })
    setup = run.BenchmarkSetup(
        models=(ModelSpec(EXPERIMENTAL, directory),),
        scenes=(small_scene(),),
        runs=1,
        warm_up_runs=0,
        loader=loader,
    )

    summary = run.run_benchmark(setup)

    model = summary.models[EXPERIMENTAL]
    assert model.is_experimental
    assert (model.attempts, model.hits, model.misses, model.invalid_answers) == (2, 1, 0, 1)
    assert model.accuracy == 0.5
    assert model.cases[1].last_predicted_point is None
    assert model.cases[1].invalid_answers == 1
    assert model.median_distance_pixels == 0.0
    assert loader.loads[0][0] == directory
    assert loader.loads[0][1].is_experimental


def test_run_benchmark_rejects_missing_directories_and_bad_counts_before_loading(tmp_path: Path) -> None:
    loader = FakeLoader({})
    missing = tmp_path / "missing"

    with pytest.raises(ValueError):
        run.run_benchmark(run.BenchmarkSetup(models=(ModelSpec(MODEL_A, missing),), loader=loader))
    with pytest.raises(ValueError):
        run.run_benchmark(run.BenchmarkSetup(models=(), loader=loader))
    with pytest.raises(ValueError):
        run.run_benchmark(run.BenchmarkSetup(models=(ModelSpec(MODEL_A, tmp_path),), runs=0, loader=loader))
    with pytest.raises(ValueError):
        run.run_benchmark(run.BenchmarkSetup(
            models=(ModelSpec(MODEL_A, tmp_path),), options=LoadOptions(side=0), loader=loader,
        ))

    assert loader.loads == []


def test_failed_model_load_reports_the_model_and_directory(tmp_path: Path) -> None:
    directory = tmp_path / "model"
    directory.mkdir()
    directory = directory.resolve()
    setup = run.BenchmarkSetup(
        models=(ModelSpec(MODEL_A, directory),),
        scenes=(small_scene(),),
        loader=FailingLoader(),
    )

    with pytest.raises(RuntimeError) as raised:
        run.run_benchmark(setup)

    assert MODEL_A in str(raised.value) and str(directory) in str(raised.value)


def test_default_scenes_have_expected_ids() -> None:
    assert [scene.id for scene in scenes_module.build_scenes()] == [
        "toolbar-base", "toolbar-mirror", "sidebar-base", "sidebar-mirror", "actions-base", "actions-mirror",
    ]


def test_cli_lists_profiles_with_experimental_flags(capsys: pytest.CaptureFixture[str]) -> None:
    assert pointer_models_cli.main(["--list-profiles"]) == 0

    catalog = json.loads(capsys.readouterr().out)
    assert set(catalog) == set(PROFILES)
    assert catalog[EXPERIMENTAL]["is_experimental"] is True
    assert catalog[MODEL_A]["is_experimental"] is False
