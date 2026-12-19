from __future__ import annotations

import json
from dataclasses import dataclass

import pytest

from benchmark import label_matrix
from benchmark.retina import SCALE, SyntheticWindow
from benchmark.text_height import (
    LANGUAGES,
    MINIMUM_TEXT_HEIGHTS,
    MODES,
    SweepSetup,
    VisionSettings,
    configure_request,
    main,
    measure_sweep,
    parse_observations,
    read_with_height,
)

BOX = [0.1, 0.1, 0.2, 0.1]


@dataclass(frozen=True)
class FakePoint:
    x: float
    y: float


@dataclass(frozen=True)
class FakeSize:
    width: float
    height: float


@dataclass(frozen=True)
class FakeRectangle:
    origin: FakePoint
    size: FakeSize

    def boundingBox(self) -> FakeRectangle:
        return self


RECT = FakeRectangle(FakePoint(0.125, 0.25), FakeSize(0.25, 0.125))


class FakeCandidate:
    def __init__(self, text: str, confidence: float, box: FakeRectangle = RECT) -> None:
        self.text = text
        self.confidence_value = confidence
        self.box = box
        self.range_calls: list[tuple[int, int]] = []

    def string(self) -> object:
        return self.text

    def confidence(self) -> float:
        return self.confidence_value

    def boundingBoxForRange_error_(self, text_range: tuple[int, int],
                                   error: object) -> tuple[FakeRectangle, object]:
        self.range_calls.append(text_range)

        return self.box, None


class FakeObservation:
    def __init__(self, candidate: FakeCandidate | None, box: FakeRectangle = RECT) -> None:
        self.candidate = candidate
        self.box = box

    def topCandidates_(self, count: int) -> list[FakeCandidate]:
        return [] if self.candidate is None else [self.candidate]

    def boundingBox(self) -> FakeRectangle:
        return self.box


class FakeRequest:
    def __init__(self) -> None:
        self.level: object = None
        self.correction: bool | None = None
        self.languages: list[str] | None = None
        self.minimum_text_heights: list[float] = []

    def setRecognitionLevel_(self, level: object) -> None:
        self.level = level

    def setUsesLanguageCorrection_(self, is_enabled: bool) -> None:
        self.correction = is_enabled

    def setRecognitionLanguages_(self, languages: list[str]) -> None:
        self.languages = languages

    def setMinimumTextHeight_(self, height: float) -> None:
        self.minimum_text_heights.append(height)


class FakeSession:
    def __init__(self, observations: list[FakeObservation], is_ok: bool = True) -> None:
        self.observations = observations
        self.is_ok = is_ok
        self.images: list[object] = []
        self.request = FakeRequest()

    def perform(self, image: object) -> list[FakeObservation] | None:
        self.images.append(image)
        return self.observations if self.is_ok else None


class FakeReader:
    def __init__(self, results: dict[tuple[str, float | None], list[tuple[str, list[float]]]],
                 ignore_per_setting: int = 0) -> None:
        self.results = results
        self.ignore_per_setting = ignore_per_setting
        self.calls: list[tuple[object, VisionSettings]] = []
        self.calls_by_setting: dict[VisionSettings, int] = {}

    def __call__(self, image: object, settings: VisionSettings) -> list[tuple[str, list[float]]]:
        self.calls.append((image, settings))
        count = self.calls_by_setting.get(settings, 0) + 1
        self.calls_by_setting[settings] = count
        if count <= self.ignore_per_setting:
            return [("Warmup", BOX)]

        return list(self.results.get((settings.level, settings.minimum_text_height), []))


def window_for(labels: tuple[str, ...] = ("Send", "Enviar")) -> SyntheticWindow:
    return SyntheticWindow(image=object(), bitmap=object(), expected_labels=labels)


def test_sweep_reports_both_modes_and_every_height_with_matrix_scoring() -> None:
    window = window_for(("Sí", "Enviar"))
    default = [("Sí", BOX), ("Enviar", BOX)]
    results = {(mode, height): list(default) for mode in MODES for height in MINIMUM_TEXT_HEIGHTS}
    results[("accurate", 0.016)] = [("Si", BOX), ("Enviar", BOX), ("Extra", BOX)]
    reader = FakeReader(results, ignore_per_setting=1)
    setup = SweepSetup(runs=2, warm_up_runs=1, window=window, read=reader)

    summary = measure_sweep(window, setup)

    assert summary.measured_runs == 2
    assert summary.warm_up_runs == 1
    assert summary.label_count == 2
    assert summary.languages == ("es-ES", "en-US")
    assert summary.image_width == label_matrix.WINDOW_WIDTH_IN_POINTS * SCALE
    assert summary.image_height == label_matrix.WINDOW_HEIGHT_IN_POINTS * SCALE
    assert summary.minimum_text_heights == MINIMUM_TEXT_HEIGHTS
    assert set(summary.modes) == set(MODES)
    for rows in summary.modes.values():
        assert [row.minimum_text_height for row in rows] == list(MINIMUM_TEXT_HEIGHTS)
        for row in rows:
            assert row.median_ms >= 0
            assert row.p95_ms >= row.median_ms
    partial = summary.modes["accurate"][2]
    assert partial.minimum_text_height == 0.016
    assert partial.exact_recall == 0.5
    assert partial.folded_recall == 1.0
    assert partial.unexpected_tokens == 1
    default_row = summary.modes["fast"][0]
    assert default_row.minimum_text_height is None
    assert default_row.exact_recall == 1.0
    assert default_row.unexpected_tokens == 0
    expected_calls = len(MODES) * len(MINIMUM_TEXT_HEIGHTS) * (1 + 2)
    assert len(reader.calls) == expected_calls
    assert all(image is window.image for image, _ in reader.calls)
    assert all(settings.languages == LANGUAGES for _, settings in reader.calls)
    assert {settings.level for _, settings in reader.calls} == set(MODES)


@pytest.mark.parametrize("arguments", [["--runs", "1"], ["--runs", "1", "--json"]])
def test_cli_prints_json_with_mode_rows_and_heights(arguments: list[str],
                                                   capsys: pytest.CaptureFixture[str]) -> None:
    window = window_for(("Send", "Enviar"))
    reader = FakeReader({(mode, height): [("Send", BOX), ("Enviar", BOX)]
                         for mode in MODES for height in MINIMUM_TEXT_HEIGHTS})
    setup = SweepSetup(runs=3, warm_up_runs=0, window=window, read=reader)

    status = main(arguments, setup=setup)

    assert status == 0
    report = json.loads(capsys.readouterr().out)
    assert report["measured_runs"] == 1
    assert report["warm_up_runs"] == 0
    assert report["label_count"] == 2
    assert set(report["modes"]) == {"accurate", "fast"}
    assert report["minimum_text_heights"] == [None, 0.03125, 0.016, 0.01, 0.005]
    for rows in report["modes"].values():
        assert [row["minimum_text_height"] for row in rows] == [None, 0.03125, 0.016, 0.01, 0.005]
        for row in rows:
            assert set(row) == {"minimum_text_height", "exact_recall", "folded_recall",
                                "unexpected_tokens", "median_ms", "p95_ms"}
            assert row["exact_recall"] == 1.0
            assert row["folded_recall"] == 1.0


@pytest.mark.parametrize("runs,warm_up_runs", [(0, 0), (1, -1)])
def test_invalid_run_counts_are_rejected_before_reading(runs: int, warm_up_runs: int) -> None:
    window = window_for()
    reader = FakeReader({})

    with pytest.raises(ValueError):
        measure_sweep(window, SweepSetup(runs=runs, warm_up_runs=warm_up_runs, window=window, read=reader))

    assert reader.calls == []


def test_empty_expected_labels_are_rejected_before_reading() -> None:
    window = window_for(())
    reader = FakeReader({})

    with pytest.raises(ValueError):
        measure_sweep(window, SweepSetup(runs=1, warm_up_runs=0, window=window, read=reader))

    assert reader.calls == []


def test_cli_rejects_zero_runs_before_reading() -> None:
    reader = FakeReader({})
    setup = SweepSetup(window=window_for(), read=reader)

    with pytest.raises(SystemExit):
        main(["--runs", "0"], setup=setup)

    assert reader.calls == []


@pytest.mark.parametrize("minimum_text_height,expected_calls",
                         [(None, []), (0.03125, [0.03125]), (0.016, [0.016]),
                          (0.01, [0.01]), (0.005, [0.005])])
def test_vision_request_keeps_platform_default_and_sets_explicit_heights(
        minimum_text_height: float | None, expected_calls: list[float]) -> None:
    request = FakeRequest()
    settings = VisionSettings("accurate", ("es-ES", "en-US"), minimum_text_height)

    configure_request(request, settings, "level:accurate")

    assert request.level == "level:accurate"
    assert request.correction is False
    assert request.languages == ["es-ES", "en-US"]
    assert request.minimum_text_heights == expected_calls


def test_vision_observations_produce_lines_and_words_with_flipped_boxes() -> None:
    line_box = FakeRectangle(FakePoint(0.25, 0.25), FakeSize(0.5, 0.125))
    word_box = FakeRectangle(FakePoint(0.25, 0.375), FakeSize(0.125, 0.125))
    candidate = FakeCandidate("Send a now", 0.9, word_box)
    observations = [
        FakeObservation(candidate, line_box),
        FakeObservation(FakeCandidate("Low", 0.2, word_box), line_box),
        FakeObservation(None, line_box),
    ]
    found = parse_observations(observations, 0.4, 8)

    assert found == [
        ("Send a now", [0.25, 0.625, 0.5, 0.125]),
        ("Send", [0.25, 0.5, 0.125, 0.125]),
        ("now", [0.25, 0.5, 0.125, 0.125]),
    ]
    assert candidate.range_calls == [(0, 4), (7, 3)]


def test_vision_pass_reads_through_the_injected_session() -> None:
    observation = FakeObservation(FakeCandidate("Send", 0.9))
    session = FakeSession([observation])
    settings = VisionSettings("fast", LANGUAGES, 0.016)
    requested: list[VisionSettings] = []

    def make_session(chosen: VisionSettings) -> FakeSession:
        requested.append(chosen)
        return session

    found = read_with_height("image", settings, make_session)

    assert requested == [settings]
    assert session.images == ["image"]
    assert found == [("Send", [0.125, 0.625, 0.25, 0.125])]


def test_failed_vision_perform_returns_no_labels() -> None:
    session = FakeSession([FakeObservation(FakeCandidate("Send", 0.9))], is_ok=False)
    settings = VisionSettings("accurate", LANGUAGES, None)

    found = read_with_height("image", settings, lambda chosen: session)

    assert found == []
