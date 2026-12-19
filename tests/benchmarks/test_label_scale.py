from __future__ import annotations

import json
from collections.abc import Sequence

import pytest

from benchmark import label_matrix
from benchmark.label_scale import (
    FAST_LEVEL,
    SCALE_FACTORS,
    ScaleSetup,
    main,
    measure_scales,
    run_scales,
    scale_image,
)
from benchmark.retina import SCALE, SyntheticWindow

BOX = [0.1, 0.1, 0.2, 0.1]
NATIVE_WIDTH = label_matrix.WINDOW_WIDTH_IN_POINTS * SCALE
NATIVE_HEIGHT = label_matrix.WINDOW_HEIGHT_IN_POINTS * SCALE


class FakeScaler:
    def __init__(self) -> None:
        self.calls: list[tuple[object, int, int]] = []

    def __call__(self, image: object, width: int, height: int) -> object:
        self.calls.append((image, width, height))

        return (image, width, height)


class FakeReader:
    def __init__(self, results_by_width: dict[int, list[tuple[str, list[float]]]],
                 ignore_per_width: int = 0) -> None:
        self.results_by_width = results_by_width
        self.ignore_per_width = ignore_per_width
        self.calls: list[tuple[object, tuple[str, ...], float, int, str]] = []
        self.calls_by_width: dict[int, int] = {}

    def __call__(self, image: object, languages: Sequence[str] | None = None,
                 min_confidence: float = 0.4, max_words_per_line: int = 8,
                 level: str = "accurate") -> list[tuple[str, list[float]]]:
        self.calls.append((image, tuple(languages or ()), min_confidence, max_words_per_line, level))
        width = image[1]
        count = self.calls_by_width.get(width, 0) + 1
        self.calls_by_width[width] = count
        if count <= self.ignore_per_width:
            return [("Warmup", BOX)]

        return list(self.results_by_width.get(width, []))


def window_for(labels: tuple[str, ...] = label_matrix.LABELS) -> SyntheticWindow:
    return SyntheticWindow(image=object(), bitmap=object(), expected_labels=labels)


def test_run_scales_measures_fast_ocr_at_native_one_and_a_half_and_logical_scale() -> None:
    window = window_for()
    exact_results = [(label, BOX) for label in label_matrix.LABELS]
    logical_results = [
        ("Si" if label == "Sí" else label, BOX)
        for label in label_matrix.LABELS
        if label != "Añadir"
    ] + [("Spam", BOX)]
    reader = FakeReader(
        {
            NATIVE_WIDTH: exact_results,
            round(label_matrix.WINDOW_WIDTH_IN_POINTS * 1.5): exact_results,
            label_matrix.WINDOW_WIDTH_IN_POINTS: logical_results,
        },
        ignore_per_width=1,
    )
    scaler = FakeScaler()
    setup = ScaleSetup(runs=2, warm_up_runs=1, window=window, read=reader, scale=scaler)

    summary = run_scales(setup)

    assert summary.measured_runs == 2
    assert summary.warm_up_runs == 1
    assert summary.label_count == len(label_matrix.LABELS) == 48
    assert summary.source_width == NATIVE_WIDTH
    assert summary.source_height == NATIVE_HEIGHT
    assert summary.level == FAST_LEVEL == "fast"
    assert list(SCALE_FACTORS) == [2.0, 1.5, 1.0]
    assert list(summary.scales) == ["2x", "1.5x", "1x"]
    assert (summary.scales["2x"].width_pixels, summary.scales["2x"].height_pixels) == (NATIVE_WIDTH, NATIVE_HEIGHT)
    assert (summary.scales["1.5x"].width_pixels, summary.scales["1.5x"].height_pixels) == (2190, 1560)
    assert (summary.scales["1x"].width_pixels, summary.scales["1x"].height_pixels) == (1460, 1040)
    for name in ("2x", "1.5x"):
        assert summary.scales[name].exact_recall == 1.0
        assert summary.scales[name].folded_recall == 1.0
        assert summary.scales[name].unexpected_tokens == 0
    logical = summary.scales["1x"]
    assert logical.exact_recall == round(46 / 48, 4)
    assert logical.folded_recall == round(47 / 48, 4)
    assert logical.unexpected_tokens == 1
    assert len(scaler.calls) == 3 * (1 + 2)
    assert all(call[0] is window.image for call in scaler.calls)
    assert [call[1] for call in scaler.calls] == [NATIVE_WIDTH] * 3 + [2190] * 3 + [1460] * 3
    assert len(reader.calls) == 3 * (1 + 2)
    assert {call[4] for call in reader.calls} == {"fast"}
    assert all(call[1] == ("es-ES", "en-US") for call in reader.calls)
    assert all(call[2] == 0.4 and call[3] == 8 for call in reader.calls)
    for scale in summary.scales.values():
        assert scale.scaling_p50_ms >= 0
        assert scale.ocr_p50_ms >= 0
        assert scale.total_p50_ms >= max(scale.scaling_p50_ms, scale.ocr_p50_ms)
        assert scale.total_p95_ms >= max(scale.scaling_p95_ms, scale.ocr_p95_ms)
        assert scale.total_p50_ms <= scale.total_p95_ms


@pytest.mark.parametrize("arguments", [["--runs", "1"], ["--runs", "1", "--json"]])
def test_cli_prints_concise_json_for_each_scale(arguments: list[str],
                                                capsys: pytest.CaptureFixture[str]) -> None:
    window = window_for(("Send", "Enviar"))
    reader = FakeReader({
        NATIVE_WIDTH: [("Send", BOX), ("Enviar", BOX)],
        round(label_matrix.WINDOW_WIDTH_IN_POINTS * 1.5): [("Send", BOX), ("Enviar", BOX)],
        label_matrix.WINDOW_WIDTH_IN_POINTS: [("Send", BOX)],
    })
    setup = ScaleSetup(runs=2, warm_up_runs=0, window=window, read=reader, scale=FakeScaler())

    status = main(arguments, setup=setup)

    assert status == 0
    report = json.loads(capsys.readouterr().out)
    assert report["measured_runs"] == 1
    assert report["warm_up_runs"] == 0
    assert report["label_count"] == 2
    assert report["level"] == "fast"
    assert report["source_width"] == NATIVE_WIDTH
    assert report["source_height"] == NATIVE_HEIGHT
    assert set(report["scales"]) == {"2x", "1.5x", "1x"}
    assert report["scales"]["2x"]["exact_recall"] == 1.0
    assert report["scales"]["1x"]["folded_recall"] == 0.5
    assert "expected_labels" not in report
    for scale in report["scales"].values():
        assert set(scale) == {
            "width_pixels", "height_pixels", "exact_recall", "folded_recall", "unexpected_tokens",
            "scaling_p50_ms", "scaling_p95_ms", "ocr_p50_ms", "ocr_p95_ms", "total_p50_ms", "total_p95_ms",
        }


@pytest.mark.parametrize("runs,warm_up_runs", [(0, 0), (1, -1)])
def test_invalid_run_counts_are_rejected(runs: int, warm_up_runs: int) -> None:
    window = window_for(("Send",))
    reader = FakeReader({})
    scaler = FakeScaler()

    with pytest.raises(ValueError):
        measure_scales(window, ScaleSetup(runs=runs, warm_up_runs=warm_up_runs, window=window,
                                          read=reader, scale=scaler))

    assert scaler.calls == []
    assert reader.calls == []


def test_empty_expected_labels_are_rejected() -> None:
    window = window_for(())
    reader = FakeReader({})
    scaler = FakeScaler()

    with pytest.raises(ValueError):
        measure_scales(window, ScaleSetup(runs=1, warm_up_runs=0, window=window, read=reader, scale=scaler))

    assert scaler.calls == []
    assert reader.calls == []


def test_cli_rejects_zero_runs_before_scaling_or_reading() -> None:
    window = window_for(("Send",))
    reader = FakeReader({})
    scaler = FakeScaler()
    setup = ScaleSetup(window=window, read=reader, scale=scaler)

    with pytest.raises(SystemExit):
        main(["--runs", "0"], setup=setup)

    assert scaler.calls == []
    assert reader.calls == []


@pytest.mark.parametrize("width,height", [(0, 10), (10, 0), (-1, 10)])
def test_scale_image_rejects_non_positive_dimensions_before_using_quartz(width: int, height: int) -> None:
    with pytest.raises(ValueError):
        scale_image(object(), width, height)
