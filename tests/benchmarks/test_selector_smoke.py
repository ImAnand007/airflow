from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from benchmark.selector_smoke import (
    BUTTON_LABELS, FILLER_COUNTS, LANGUAGES, REQUESTS, WARM_UP_RUNS, ModelFolders,
    Request, force_offline_environment, is_abstention, is_correct_target, main, run_smoke,
    synthetic_snapshot, validate_models_folder,
)
from runtime.actions import Action
from runtime.snapshot import Element, Snapshot


@dataclass
class FakeCall:
    ms_prefilter: float
    ms_first_token: float | None
    ms_total: float


class FakeSelector:
    def __init__(self, answers: dict[str, list[Action]], timings: list[FakeCall] | None = None) -> None:
        self.answers = answers
        self.timings = timings or []
        self.calls: list[tuple[str, str, int]] = []
        self.primed: list[int] = []
        self.primed_labels: list[tuple[str, ...]] = []
        self.last = FakeCall(0.0, None, 0.0)

    def prime(self, snapshot: Snapshot) -> float:
        self.primed.append(len(snapshot.elements))
        self.primed_labels.append(tuple(element.label for element in snapshot.elements))
        return 0.0

    def plan(self, language: str, transcript: str, snapshot: Snapshot,
             history: list[str]) -> Iterator[Action]:
        index = len(self.calls)
        self.calls.append((language, transcript, len(snapshot.elements)))
        self.last = self.timings[index] if index < len(self.timings) else FakeCall(1.0, 2.0, 3.0)
        yield from self.answers.get(transcript, [])


class FakeFactory:
    def __init__(self, selector: FakeSelector) -> None:
        self.selector = selector
        self.calls: list[ModelFolders] = []

    def __call__(self, folders: ModelFolders) -> FakeSelector:
        self.calls.append(folders)
        return self.selector


def write_models(root: Path) -> Path:
    for part in ("selector", "prefilter"):
        folder = root / part
        folder.mkdir(parents=True)
        (folder / "config.json").write_text("{}", encoding="utf-8")
        (folder / "model.safetensors").write_text("", encoding="utf-8")
    return root


def correct_answers(snapshot: Snapshot) -> dict[str, list[Action]]:
    target_ids = {element.label: element.id for element in snapshot.elements}
    return {
        request.command: [Action("press", target=target_ids[request.target_label]), Action("done")]
        for request in REQUESTS
    }


def mixed_answers(snapshot: Snapshot) -> dict[str, list[Action]]:
    answers = correct_answers(snapshot)
    english = next(request for request in REQUESTS if request.language == "en")
    spanish = next(request for request in REQUESTS if request.language == "es")
    answers[english.command] = [Action("wait")]
    answers[spanish.command] = [Action("press", target=2)]
    return answers


def timed_calls() -> list[FakeCall]:
    cold = FakeCall(ms_prefilter=100.0, ms_first_token=500.0, ms_total=900.0)
    warm_up = FakeCall(ms_prefilter=50.0, ms_first_token=200.0, ms_total=400.0)
    measured_first = [FakeCall(30.0, float(milliseconds), 90.0) for milliseconds in range(10, 130, 10)]
    measured_large = [FakeCall(31.0, 222.0, 91.0)] * len(REQUESTS)
    return [cold, warm_up, *measured_first, *measured_large]


def test_synthetic_snapshot_has_the_fixed_buttons_and_both_filler_sizes() -> None:
    assert BUTTON_LABELS == (
        "Print", "Move", "Back", "Copy", "Close", "Cancel",
        "Help", "Preview", "Find", "Export", "Options", "Refresh",
    )
    small = synthetic_snapshot(36)
    assert [element.id for element in small.elements] == list(range(1, 49))
    assert [element.label for element in small.elements[:12]] == list(BUTTON_LABELS)
    assert all(element.kind == "button" and element.role == "AXButton" for element in small.elements)
    assert small.elements[12].label == "File 1"
    assert small.elements[-1].label == "File 36"
    large = synthetic_snapshot(148)
    assert len(large.elements) == 160
    assert large.elements[-1].label == "File 148"


def test_requests_cover_both_languages_and_existing_button_labels() -> None:
    assert LANGUAGES == ("en", "es")
    assert len(REQUESTS) >= 6
    assert {request.language for request in REQUESTS} == set(LANGUAGES)
    counts = {language: sum(request.language == language for request in REQUESTS) for language in LANGUAGES}
    assert all(count >= 3 for count in counts.values())
    assert all(request.target_label in BUTTON_LABELS for request in REQUESTS)
    assert len({request.command for request in REQUESTS}) == len(REQUESTS)


def test_missing_local_model_files_are_rejected_before_the_factory_runs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    factory = FakeFactory(FakeSelector({}))

    with pytest.raises(SystemExit) as caught:
        main(["--models", str(tmp_path / "missing")], selector_factory=factory)

    assert caught.value.code == 2
    assert factory.calls == []
    assert "config.json" in capsys.readouterr().err


def test_models_folder_requires_both_parts_and_both_files(tmp_path: Path) -> None:
    root = write_models(tmp_path / "models")
    assert validate_models_folder(root) == ModelFolders(root / "selector", root / "prefilter")
    (root / "prefilter" / "model.safetensors").unlink()
    with pytest.raises(ValueError, match="prefilter/model.safetensors"):
        validate_models_folder(root)


def test_force_offline_environment_forces_flags_and_drops_overrides() -> None:
    environment = {
        "HF_HUB_OFFLINE": "0", "TRANSFORMERS_OFFLINE": "0", "FREEFALL_CLOUD": "1",
        "FREEFALL_MODELS_OFFLINE": "0", "FREEFALL_SELECTOR_MODEL": "hub/selector",
        "CHE_SELECTOR_MODEL": "hub/old-selector", "FREEFALL_SELECTOR_ADAPTER": "adapters/selector",
        "CHE_SELECTOR_ADAPTER": "adapters/old", "FREEFALL_PREFILTER": "hub/prefilter",
        "CHE_PREFILTER": "hub/old-prefilter", "FREEFALL_K": "32", "CHE_K": "16",
        "FREEFALL_MODELS_URL": "https://models.example.test", "CHE_MODELS_URL": "https://old.example.test",
        "CHE_CLOUD": "1", "CHE_MODELS_OFFLINE": "0", "KEEP": "1",
    }

    force_offline_environment(environment)

    assert environment == {
        "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
        "FREEFALL_CLOUD": "0", "FREEFALL_MODELS_OFFLINE": "1", "KEEP": "1",
    }


@pytest.mark.parametrize("actions", [
    [Action("press", target=1)],
    [Action("press", target=1), Action("done")],
])
def test_one_press_on_accepted_target_with_optional_done_is_correct(actions: list[Action]) -> None:
    assert is_correct_target(actions, synthetic_snapshot(36), REQUESTS[0])


@pytest.mark.parametrize("actions", [
    [], [Action("wait")], [Action("press", target=2)], [Action("press", target=1), Action("press", target=2)],
    [Action("press", target=1), Action("done"), Action("done")], [Action("press", target=1), Action("wait")],
    [Action("press", target=1, start=(4, 4))], [Action("done")],
])
def test_other_action_shapes_are_not_a_correct_target(actions: list[Action]) -> None:
    assert not is_correct_target(actions, synthetic_snapshot(36), REQUESTS[0])


def test_target_acceptance_uses_accepted_element_labels() -> None:
    snapshot = Snapshot(app={"name": "Freefall"}, elements=[
        Element(id=1, role="AXButton", kind="button", label="Other"),
        Element(id=2, role="AXButton", kind="button", label="Help"),
    ])
    request = Request("es", "ayuda", "Ayuda", accepted_labels=("Help",))
    assert is_correct_target([Action("press", target=2)], snapshot, request)
    assert not is_correct_target([Action("press", target=1)], snapshot, request)


def test_abstention_counts_wait_and_empty_replies_only() -> None:
    assert is_abstention([])
    assert is_abstention([Action("wait")])
    assert not is_abstention([Action("done")])
    assert not is_abstention([Action("press", target=1)])


def test_cli_prints_only_aggregate_json_with_correctness_abstention_and_timings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    root = write_models(tmp_path / "models")
    selector = FakeSelector(mixed_answers(synthetic_snapshot(36)), timed_calls())
    factory = FakeFactory(selector)

    status = main(["--models", str(root)], selector_factory=factory)
    output = capsys.readouterr().out
    report = json.loads(output)

    assert status == 0
    assert factory.calls == [ModelFolders(root / "selector", root / "prefilter")]
    assert selector.primed == [48, 160]
    assert len(selector.calls) == 2 + len(FILLER_COUNTS) * len(REQUESTS)
    assert set(report) == {"repeats", "warm_up_runs", "initial_cold", "warm_up", "sizes"}
    assert report["repeats"] == 1
    assert report["warm_up_runs"] == WARM_UP_RUNS == 1
    assert report["initial_cold"] == {"first_token_ms": 500.0, "prefilter_ms": 100.0, "decision_ms": 900.0}
    assert report["warm_up"] == {"first_token_ms": 200.0, "prefilter_ms": 50.0, "decision_ms": 400.0}
    assert set(report["sizes"]) == {"36", "148"}
    small = report["sizes"]["36"]
    assert (small["filler_count"], small["button_count"]) == (36, 48)
    assert small["languages"]["en"] == {
        "requests": 6, "correct": 5, "accuracy": round(5 / 6, 4),
        "abstentions": 1, "abstention_rate": round(1 / 6, 4),
    }
    assert small["languages"]["es"] == {
        "requests": 6, "correct": 5, "accuracy": round(5 / 6, 4),
        "abstentions": 0, "abstention_rate": 0.0,
    }
    assert small["timings"] == {
        "first_token_p50_ms": 65.0, "first_token_p95_ms": 114.5,
        "prefilter_p50_ms": 30.0, "prefilter_p95_ms": 30.0, "decision_p50_ms": 90.0, "decision_p95_ms": 90.0,
    }
    large = report["sizes"]["148"]
    assert (large["filler_count"], large["button_count"]) == (148, 160)
    assert large["timings"]["first_token_p50_ms"] == large["timings"]["first_token_p95_ms"] == 222.0
    assert large["timings"]["prefilter_p50_ms"] == 31.0 and large["timings"]["decision_p95_ms"] == 91.0
    assert all(request.command not in output for request in REQUESTS)
    assert all(label not in output for label in BUTTON_LABELS)
    assert "File 1" not in output and "press" not in output and str(root) not in output


def test_cli_repeats_multiplies_measured_calls_and_keeps_warmup(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    root = write_models(tmp_path / "models")
    selector = FakeSelector(correct_answers(synthetic_snapshot(36)))
    factory = FakeFactory(selector)

    status = main(["--models", str(root), "--repeats", "2"], selector_factory=factory)
    report = json.loads(capsys.readouterr().out)

    assert status == 0
    assert report["repeats"] == 2
    assert len(selector.calls) == 2 + len(FILLER_COUNTS) * len(REQUESTS) * 2
    assert selector.primed == [48, 160]
    assert report["sizes"]["36"]["languages"]["en"]["requests"] == 12


@pytest.mark.parametrize("repeats", ["0", "-1"])
def test_cli_rejects_nonpositive_repeats_before_loading(tmp_path: Path, repeats: str) -> None:
    root = write_models(tmp_path / "models")
    factory = FakeFactory(FakeSelector({}))

    with pytest.raises(SystemExit) as caught:
        main(["--models", str(root), "--repeats", repeats], selector_factory=factory)

    assert caught.value.code == 2
    assert factory.calls == []


def test_run_smoke_rejects_nonpositive_repeats_before_validating(tmp_path: Path) -> None:
    factory = FakeFactory(FakeSelector({}))

    with pytest.raises(ValueError):
        run_smoke(tmp_path / "missing", repeats=0, selector_factory=factory)
    assert factory.calls == []


LONG_LABEL = "Project {index} - building an example from the Documents folder - file details 2026"


def test_mixed_labels_replace_every_twentieth_filler_starting_at_zero() -> None:
    fillers = synthetic_snapshot(148, mixed_labels=True).elements[12:]
    long_labels = [element.label for element in fillers if element.label.startswith("Project ")]
    assert long_labels == [LONG_LABEL.format(index=index) for index in range(0, 148, 20)]
    assert fillers[1].label == "File 2" and fillers[21].label == "File 22"


def test_cli_mixed_labels_is_opt_in_and_keeps_workload(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = write_models(tmp_path / "models")
    default_selector = FakeSelector(correct_answers(synthetic_snapshot(36)))
    mixed_selector = FakeSelector(correct_answers(synthetic_snapshot(36)))

    assert main(["--models", str(root)], selector_factory=FakeFactory(default_selector)) == 0
    default_sizes = json.loads(capsys.readouterr().out)["sizes"]
    assert main(["--models", str(root), "--mixed-labels"], selector_factory=FakeFactory(mixed_selector)) == 0
    mixed_sizes = json.loads(capsys.readouterr().out)["sizes"]

    assert default_sizes == mixed_sizes
    default_labels, mixed_labels = default_selector.primed_labels, mixed_selector.primed_labels
    assert default_labels[0][12] == "File 1" and not any(label.startswith("Project ") for label in default_labels[0])
    assert [mixed_labels[0][index] for index in (12, 32)] == [
        LONG_LABEL.format(index=offset) for offset in (0, 20)]
    assert mixed_labels[1][12:].count(LONG_LABEL.format(index=140)) == 1
    assert mixed_selector.primed == default_selector.primed == [48, 160]
    assert len(mixed_selector.calls) == 2 + len(FILLER_COUNTS) * len(REQUESTS)
