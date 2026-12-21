from __future__ import annotations

import json
from collections.abc import Sequence

import pytest

from benchmark.vision_chain import BenchmarkSetup, main, run_benchmark
from benchmark.vision_scene import Scene, TruthLabel

FRAME = (-400.0, -300.0, 200.0, 200.0)
WIDTH = 200
HEIGHT = 200
SEND = TruthLabel("Send", (-360.0, -260.0, 60.0, 20.0))
SAVE = TruthLabel("Save", (-360.0, -140.0, 60.0, 20.0), is_known_in_ax=True)
SCENE = Scene(name="2x", scale=2, image=object(), frame=FRAME, image_width=WIDTH * 2,
              image_height=HEIGHT * 2, labels=(SEND, SAVE))
LEVELS = ("accurate", "fast", "ui")


def normalize(box: tuple[float, float, float, float]) -> list[float]:
    x, y, width, height = box

    return [(x - FRAME[0]) / FRAME[2], (y - FRAME[1]) / FRAME[3], width / FRAME[2], height / FRAME[3]]


class FakeReader:
    def __init__(self, results_by_level: dict[str, list[tuple[str, list[float]]]]) -> None:
        self.results_by_level = results_by_level
        self.calls: list[str] = []

    def __call__(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                 max_words_per_line: int = 8,
                 level: str = "ui") -> list[tuple[str, list[float]]]:
        self.calls.append(level)

        return list(self.results_by_level.get(level, []))


class SequenceReader:
    def __init__(self, results_by_level: dict[str, list[list[tuple[str, list[float]]]]]) -> None:
        self.results_by_level = results_by_level
        self.calls_by_level: dict[str, int] = {}

    def __call__(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                 max_words_per_line: int = 8,
                 level: str = "ui") -> list[tuple[str, list[float]]]:
        count = self.calls_by_level.get(level, 0)
        self.calls_by_level[level] = count + 1
        results = self.results_by_level[level]

        return list(results[count]) if count < len(results) else []


class DenyAllowed:
    def __call__(self) -> bool:
        return False


def test_diagnostics_distinguish_empty_known_only_and_added_readings_per_mode_and_scene() -> None:
    one_x = Scene(name="1x", scale=1, image=object(), frame=FRAME, image_width=WIDTH, image_height=HEIGHT,
                  labels=(SEND, SAVE))
    reader = FakeReader({
        "accurate": [],
        "fast": [("Save", normalize(SAVE.frame))],
        "ui": [("Send", normalize(SEND.frame)), ("Save", normalize(SAVE.frame))],
    })
    setup = BenchmarkSetup(runs=2, warm_up_runs=0, scenes=(SCENE, one_x), read=reader)

    summary = run_benchmark(setup)

    expected = {
        "accurate": (2, 0, 0),
        "fast": (0, 2, 0),
        "default": (0, 0, 2),
    }
    for mode, entry in summary.modes.items():
        assert (entry.privacy_checked, entry.privacy_suppressed) == (3, 3)
        for case in entry.scenes.values():
            assert case.readings_without_labels == expected[mode][0]
            assert case.readings_with_labels_without_added_elements == expected[mode][1]
            assert case.readings_with_added_elements == expected[mode][2]


def test_diagnostics_exclude_warmups_and_privacy_probes() -> None:
    warm_up = [("Send", normalize(SEND.frame))]
    known_only = [("Save", normalize(SAVE.frame))]
    reader = SequenceReader({
        level: [warm_up, [], known_only] for level in LEVELS
    })
    setup = BenchmarkSetup(runs=2, warm_up_runs=1, scenes=(SCENE,), read=reader)

    summary = run_benchmark(setup)

    for entry in summary.modes.values():
        assert (entry.privacy_checked, entry.privacy_suppressed) == (3, 3)
        case = entry.scenes["2x"]
        assert (case.readings_without_labels, case.readings_with_labels_without_added_elements,
                case.readings_with_added_elements) == (1, 1, 0)
        assert (case.matched, case.missing, case.unmatched, case.wrong_position) == (0, 2, 0, 0)


def test_denied_looking_counts_each_measured_run_without_labels() -> None:
    reader = FakeReader({level: [("Send", normalize(SEND.frame))] for level in LEVELS})
    setup = BenchmarkSetup(runs=2, warm_up_runs=0, scenes=(SCENE,), read=reader, allowed=DenyAllowed())

    summary = run_benchmark(setup)

    assert reader.calls == ["accurate", "fast", "ui"]
    for entry in summary.modes.values():
        assert (entry.privacy_checked, entry.privacy_suppressed) == (3, 3)
        case = entry.scenes["2x"]
        assert (case.readings_without_labels, case.readings_with_labels_without_added_elements,
                case.readings_with_added_elements) == (2, 0, 0)


@pytest.mark.parametrize("arguments", [["--runs", "1"], ["--runs", "1", "--json"]])
def test_cli_prints_diagnostic_counters_with_existing_summary(arguments: list[str],
                                                               capsys: pytest.CaptureFixture[str]) -> None:
    reader = FakeReader({level: [("Send", normalize(SEND.frame))] for level in LEVELS})
    setup = BenchmarkSetup(runs=5, warm_up_runs=0, scenes=(SCENE,), read=reader)

    status = main(arguments, setup=setup)

    assert status == 0
    report = json.loads(capsys.readouterr().out)
    assert report["measured_runs"] == 1
    for mode in report["modes"].values():
        assert (mode["privacy_checked"], mode["privacy_suppressed"]) == (3, 3)
        case = mode["scenes"]["2x"]
        assert case["readings_without_labels"] == 0
        assert case["readings_with_labels_without_added_elements"] == 0
        assert case["readings_with_added_elements"] == 1
        assert case["matched"] == 1
