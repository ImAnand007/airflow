from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from benchmark.pointer_models import main
from benchmark.pointer_models_local import LoadOptions
from benchmark.pointer_models_profiles import PointerProfile, profile_for
from benchmark.pointer_models_run import BenchmarkSetup
from benchmark.pointer_models_scenes import GroundTruthTarget, SyntheticScene
from benchmark.pointer_models_schema import ModelSpec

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


class FakeAnswerer:
    def ask(self, picture: Image.Image, target: str) -> str:
        return '{"x": 200, "y": 200}' if target == "Save" else '{"x": 700, "y": 700}'


class RecordingLoader:
    def __init__(self) -> None:
        self.loads: list[tuple[Path, PointerProfile, LoadOptions]] = []

    def load(self, directory: Path, profile: PointerProfile, options: LoadOptions) -> FakeAnswerer:
        self.loads.append((directory, profile, options))
        return FakeAnswerer()


class FailingLoader:
    def __init__(self) -> None:
        self.loads: list[Path] = []

    def load(self, directory: Path, profile: PointerProfile, options: LoadOptions) -> FakeAnswerer:
        self.loads.append(directory)
        raise OSError("missing weights")


def test_cli_accepts_explicit_local_directories_and_prints_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    loader = RecordingLoader()
    setup = BenchmarkSetup(models=(), scenes=(small_scene(),), runs=1, warm_up_runs=0, loader=loader)

    status = main(
        ["--model", f"{MODEL_A}={first}", "--model", MODEL_B, str(second), "--runs", "1", "--warm-up", "0"],
        setup=setup,
    )

    assert status == 0
    document = json.loads(capsys.readouterr().out)
    assert document["measured_runs"] == 1
    assert set(document["models"]) == {MODEL_A, MODEL_B}
    assert [load[0] for load in loader.loads] == [first.resolve(), second.resolve()]


def test_cli_experimental_profile_is_selected_only_by_explicit_directory(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    directory = tmp_path / "holo-4b"
    directory.mkdir()
    loader = RecordingLoader()
    setup = BenchmarkSetup(models=(), scenes=(small_scene(),), runs=1, warm_up_runs=0, loader=loader)

    status = main(["--model", f"{EXPERIMENTAL}={directory}", "--runs", "1", "--warm-up", "0"], setup=setup)

    assert status == 0
    document = json.loads(capsys.readouterr().out)
    assert document["models"][EXPERIMENTAL]["is_experimental"] is True
    assert loader.loads[0][0] == directory.resolve()
    assert loader.loads[0][1] == profile_for(EXPERIMENTAL)


def test_cli_rejects_bad_model_arguments_counts_and_options_before_loading(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    directory = tmp_path / "model"
    directory.mkdir()
    invalid_arguments = (
        ["--model", f"unknown/model={directory}"],
        ["--model", f"{MODEL_A}={tmp_path / 'missing'}"],
        ["--model", MODEL_A],
        ["--model", f"{MODEL_A}={directory}", "--model", f"{MODEL_A}={directory}"],
        ["--model", f"{MODEL_A}={directory}", "--runs", "0"],
        ["--model", f"{MODEL_A}={directory}", "--side", "0"],
    )
    for arguments in invalid_arguments:
        loader = RecordingLoader()
        setup = BenchmarkSetup(models=(), scenes=(small_scene(),), runs=1, warm_up_runs=0, loader=loader)

        with pytest.raises(SystemExit) as raised:
            main(arguments, setup=setup)

        assert raised.value.code == 2
        assert capsys.readouterr().out == ""
        assert loader.loads == []


def test_cli_reports_a_model_load_failure_on_stderr_without_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    directory = tmp_path / "model"
    directory.mkdir()
    setup = BenchmarkSetup(
        models=(ModelSpec(MODEL_B, directory),),
        scenes=(small_scene(),),
        runs=1,
        warm_up_runs=0,
        loader=FailingLoader(),
    )

    with pytest.raises(SystemExit) as raised:
        main(["--runs", "1", "--warm-up", "0"], setup=setup)

    assert raised.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert MODEL_B in captured.err and str(directory.resolve()) in captured.err
