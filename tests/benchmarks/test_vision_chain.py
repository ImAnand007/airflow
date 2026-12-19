from __future__ import annotations

import json
from collections.abc import Sequence

import pytest

from benchmark import vision_chain
from benchmark.vision_chain import BenchmarkSetup, main, run_benchmark
from benchmark.vision_scene import Scene, TruthLabel, build_scene, score_visible_labels
from runtime.axtree import Element

WIDTH = 200
HEIGHT = 200
FRAME = (-400.0, -300.0, float(WIDTH), float(HEIGHT))
SEND = (-360.0, -260.0, 60.0, 20.0)
ENVIAR = (-360.0, -200.0, 60.0, 20.0)
SAVE = (-360.0, -140.0, 60.0, 20.0)
LABELS = (
    TruthLabel("Send", SEND),
    TruthLabel("Enviar", ENVIAR),
    TruthLabel("Save", SAVE, is_known_in_ax=True),
)
LEVELS = ("accurate", "fast", "ui")


def normalize(box: tuple[float, float, float, float]) -> list[float]:
    x, y, width, height = box

    return [(x - FRAME[0]) / FRAME[2], (y - FRAME[1]) / FRAME[3], width / FRAME[2], height / FRAME[3]]


def fake_scene(scale: int, labels: tuple[TruthLabel, ...] = LABELS) -> Scene:
    return Scene(name=f"{scale}x", scale=scale, image=object(), frame=FRAME,
                 image_width=WIDTH * scale, image_height=HEIGHT * scale, labels=labels)


class FakeReader:
    def __init__(self, results_by_level: dict[str, list[tuple[str, list[float]]]],
                 ignore_first: int = 0) -> None:
        self.results_by_level = results_by_level
        self.ignore_first = ignore_first
        self.calls: list[tuple[object, tuple[str, ...], float, int, str]] = []
        self.calls_by_key: dict[tuple[int, str], int] = {}

    def __call__(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                 max_words_per_line: int = 8,
                 level: str = "ui") -> list[tuple[str, list[float]]]:
        self.calls.append((image, tuple(languages or ()), min_confidence, max_words_per_line, level))
        key = (id(image), level)
        count = self.calls_by_key.get(key, 0) + 1
        self.calls_by_key[key] = count
        if count <= self.ignore_first:
            return [("Warmup", [0.5, 0.5, 0.1, 0.1])]

        return list(self.results_by_level.get(level, []))


class SequenceReader:
    def __init__(self, results_by_level: dict[str, list[list[tuple[str, list[float]]]]]) -> None:
        self.results_by_level = results_by_level
        self.calls_by_key: dict[tuple[int, str], int] = {}

    def __call__(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                 max_words_per_line: int = 8,
                 level: str = "ui") -> list[tuple[str, list[float]]]:
        key = (id(image), level)
        count = self.calls_by_key.get(key, 0)
        self.calls_by_key[key] = count + 1
        results = self.results_by_level[level]

        return list(results[count]) if count < len(results) else []


class DenyAllowed:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> bool:
        self.calls += 1

        return False


def found_labels() -> list[tuple[str, list[float]]]:
    return [("Send", normalize(SEND)), ("Enviar", normalize(ENVIAR)), ("Save", normalize(SAVE))]


def test_benchmark_scores_injected_scenes_in_every_mode_with_known_ax_labels() -> None:
    scenes = (fake_scene(2), fake_scene(1))
    reader = FakeReader({level: found_labels() for level in LEVELS}, ignore_first=1)
    setup = BenchmarkSetup(runs=2, warm_up_runs=1, scenes=scenes, read=reader)

    summary = run_benchmark(setup)

    assert (summary.measured_runs, summary.warm_up_runs) == (2, 1)
    assert summary.languages == ("es-ES", "en-US")
    assert set(summary.modes) == {"accurate", "fast", "default"}
    for mode, entry in summary.modes.items():
        assert entry.level == {"accurate": "accurate", "fast": "fast", "default": "ui"}[mode]
        assert entry.expected == 8
        assert (entry.matched, entry.missing, entry.unmatched, entry.wrong_position) == (8, 0, 0, 0)
        assert (entry.privacy_checked, entry.privacy_suppressed) == (4, 4)
        assert entry.p50_ms >= 0 and entry.p95_ms >= entry.p50_ms
        assert set(entry.scenes) == {"2x", "1x"}
        for name, case in entry.scenes.items():
            assert case.scale == (2 if name == "2x" else 1)
            assert (case.image_width, case.image_height) == (WIDTH * case.scale, HEIGHT * case.scale)
            assert case.frame == FRAME
            assert (case.expected, case.known_in_ax) == (4, 2)
            assert (case.matched, case.missing, case.unmatched, case.wrong_position) == (4, 0, 0, 0)
            assert case.p50_ms >= 0 and case.p95_ms >= case.p50_ms

    levels = [call[4] for call in reader.calls]
    assert {level: levels.count(level) for level in set(levels)} == {"accurate": 7, "fast": 7, "ui": 7}
    assert all(call[1] == ("es-ES", "en-US") and call[2] == 0.4 and call[3] == 1 for call in reader.calls)
    assert {id(call[0]) for call in reader.calls} == {id(scene.image) for scene in scenes}


def test_scoring_counts_missing_unmatched_and_wrong_position_labels() -> None:
    labels = LABELS + (TruthLabel("Delete", SAVE),)
    added = [
        Element(id=1, role="AXStaticText", kind="link", label="Send", frame=list(SEND)),
        Element(id=2, role="AXStaticText", kind="link", label="Enviar", frame=[-100.0, -100.0, 20.0, 20.0]),
        Element(id=3, role="AXStaticText", kind="link", label="Extra", frame=list(SEND)),
        Element(id=4, role="AXStaticText", kind="link", label="Save", frame=list(SAVE)),
    ]

    score = score_visible_labels(labels, added)

    assert (score.expected, score.matched, score.missing, score.unmatched, score.wrong_position) == (3, 1, 1, 2, 1)


def test_scoring_accepts_center_on_truth_edge_and_rejects_malformed_frames() -> None:
    truth = (TruthLabel("Send", (0.0, 0.0, 10.0, 10.0)),)
    on_edge = Element(id=1, role="AXStaticText", kind="link", label="Send", frame=[-5.0, -5.0, 10.0, 10.0])
    malformed = Element(id=2, role="AXStaticText", kind="link", label="send", frame=None)

    assert score_visible_labels(truth, [on_edge]).matched == 1
    assert score_visible_labels(truth, [malformed]).wrong_position == 1


def test_augment_reports_wrong_position_and_unmatched_labels_against_synthetic_truth() -> None:
    scene = fake_scene(2)
    found = [("Send", [0.8, 0.8, 0.1, 0.05]), ("Extra", normalize(SEND))]
    reader = FakeReader({level: found for level in LEVELS})
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, scenes=(scene,), read=reader)

    summary = run_benchmark(setup)

    for entry in summary.modes.values():
        case = entry.scenes["2x"]
        assert (case.matched, case.missing, case.unmatched, case.wrong_position) == (0, 1, 1, 1)


def test_counts_include_earlier_bad_frames_and_exclude_warmups() -> None:
    scene = fake_scene(2)
    warm_up = [("Warmup", normalize(SEND))]
    bad_frame = [("Send", [0.8, 0.8, 0.1, 0.05]), ("Extra", normalize(SEND))]
    reader = SequenceReader({level: [warm_up, bad_frame, found_labels()] for level in LEVELS})
    setup = BenchmarkSetup(runs=2, warm_up_runs=1, scenes=(scene,), read=reader)

    summary = run_benchmark(setup)

    for entry in summary.modes.values():
        assert entry.expected == 4
        assert (entry.matched, entry.missing, entry.unmatched, entry.wrong_position) == (2, 1, 1, 1)
        case = entry.scenes["2x"]
        assert (case.expected, case.known_in_ax) == (4, 2)
        assert (case.matched, case.missing, case.unmatched, case.wrong_position) == (2, 1, 1, 1)


def test_injected_allowed_denial_suppresses_scene_reads_and_still_checks_privacy() -> None:
    scene = fake_scene(2)
    reader = FakeReader({level: [("Send", normalize(SEND))] for level in LEVELS})
    allowed = DenyAllowed()
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, scenes=(scene,), read=reader, allowed=allowed)

    summary = run_benchmark(setup)

    assert allowed.calls == 3
    assert len(reader.calls) == 3
    for entry in summary.modes.values():
        case = entry.scenes["2x"]
        assert (case.matched, case.missing, case.unmatched, case.wrong_position) == (0, 2, 0, 0)
        assert (entry.privacy_checked, entry.privacy_suppressed) == (4, 4)


@pytest.mark.parametrize("arguments", [["--runs", "2"], ["--runs", "2", "--json"]])
def test_cli_prints_json_for_requested_runs(arguments: list[str],
                                            capsys: pytest.CaptureFixture[str]) -> None:
    scenes = (fake_scene(2), fake_scene(1))
    reader = FakeReader({level: found_labels()[:2] for level in LEVELS})
    setup = BenchmarkSetup(runs=5, warm_up_runs=0, scenes=scenes, read=reader)

    status = main(arguments, setup=setup)

    assert status == 0
    report = json.loads(capsys.readouterr().out)
    assert report["measured_runs"] == 2
    assert report["warm_up_runs"] == 0
    assert report["languages"] == ["es-ES", "en-US"]
    assert set(report["modes"]) == {"accurate", "fast", "default"}
    for name in ("accurate", "fast", "default"):
        mode = report["modes"][name]
        assert mode["level"] == {"accurate": "accurate", "fast": "fast", "default": "ui"}[name]
        assert mode["expected"] == 8
        assert (mode["matched"], mode["missing"], mode["unmatched"], mode["wrong_position"]) == (8, 0, 0, 0)
        assert (mode["privacy_checked"], mode["privacy_suppressed"]) == (4, 4)
        assert set(mode["scenes"]) == {"2x", "1x"}
        for case in mode["scenes"].values():
            assert case["frame"] == list(FRAME)
            assert (case["expected"], case["known_in_ax"]) == (4, 2)
            assert (case["matched"], case["missing"], case["unmatched"], case["wrong_position"]) == (4, 0, 0, 0)
            assert case["p50_ms"] >= 0 and case["p95_ms"] >= case["p50_ms"]
    assert len(reader.calls) == 3 * (2 * 2 + 1)


@pytest.mark.parametrize("runs,warm_up_runs", [(0, 0), (1, -1)])
def test_invalid_run_counts_are_rejected_before_reading(runs: int, warm_up_runs: int) -> None:
    reader = FakeReader({level: [] for level in LEVELS})
    setup = BenchmarkSetup(runs=runs, warm_up_runs=warm_up_runs, scenes=(fake_scene(2),), read=reader)

    with pytest.raises(ValueError):
        run_benchmark(setup)

    assert reader.calls == []


def test_cli_rejects_zero_runs_before_reading() -> None:
    reader = FakeReader({level: [] for level in LEVELS})
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, scenes=(fake_scene(2),), read=reader)

    with pytest.raises(SystemExit):
        main(["--runs", "0", "--json"], setup=setup)

    assert reader.calls == []


def test_scenes_need_an_expected_visible_label_and_supported_scale() -> None:
    reader = FakeReader({level: [] for level in LEVELS})
    only_known = (TruthLabel("Save", SAVE, is_known_in_ax=True),)
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, scenes=(fake_scene(2, only_known),), read=reader)

    with pytest.raises(ValueError):
        run_benchmark(setup)

    assert reader.calls == []
    with pytest.raises(ValueError):
        build_scene(3)


def test_empty_scene_list_is_rejected() -> None:
    reader = FakeReader({level: [] for level in LEVELS})
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, scenes=(), read=reader)

    with pytest.raises(ValueError):
        run_benchmark(setup)

    assert reader.calls == []


def test_reader_for_mode_rejects_unknown_mode() -> None:
    with pytest.raises(ValueError):
        vision_chain.reader_for_mode("turbo", FakeReader({}))
