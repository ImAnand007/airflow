from __future__ import annotations

import json
from collections.abc import Sequence

import pytest

from benchmark.label_matrix import (
    COLUMNS,
    FONT_SIZES_IN_POINTS,
    LABEL_CASES,
    LABEL_ROWS,
    LABELS,
    MODES,
    ROW_STYLES,
    WINDOW_HEIGHT_IN_POINTS,
    WINDOW_WIDTH_IN_POINTS,
    MatrixSetup,
    evaluate_labels,
    main,
    measure_matrix,
    run_matrix,
)
from benchmark.retina import SCALE, SyntheticWindow

BOX = [0.1, 0.1, 0.2, 0.1]


class FakeReader:
    def __init__(self, results_by_level: dict[str, list[tuple[str, list[float]]]],
                 ignore_per_level: int = 0) -> None:
        self.results_by_level = results_by_level
        self.ignore_per_level = ignore_per_level
        self.calls: list[tuple[object, tuple[str, ...], float, int, str]] = []
        self.calls_by_level: dict[str, int] = {}

    def __call__(self, image: object, languages: Sequence[str] | None = None,
                 min_confidence: float = 0.4, max_words_per_line: int = 8,
                 level: str = "accurate") -> list[tuple[str, list[float]]]:
        self.calls.append((image, tuple(languages or ()), min_confidence, max_words_per_line, level))
        count = self.calls_by_level.get(level, 0) + 1
        self.calls_by_level[level] = count

        if count <= self.ignore_per_level:
            return [("Warmup", BOX)]

        return list(self.results_by_level.get(level, []))


def window_for(labels: tuple[str, ...] = ("Send", "Enviar")) -> SyntheticWindow:
    return SyntheticWindow(image=object(), bitmap=object(), expected_labels=labels)


def test_label_matrix_covers_both_languages_accents_short_words_mixed_case_sizes_and_contrast() -> None:
    assert len(LABELS) == len(LABEL_CASES) == len(set(LABELS))
    assert len(LABEL_ROWS) == len(ROW_STYLES)
    assert all(len(row) == COLUMNS for row in LABEL_ROWS)
    assert any("ñ" in label for label in LABELS)
    assert any("ó" in label for label in LABELS)
    assert {"Send", "Enviar", "Save", "Save as", "Guardar", "Guardar como"} <= set(LABELS)
    assert {"Ok", "No", "Sí", "Yes"} <= set(LABELS)
    assert any(
        any(character.isupper() for character in label[1:]) and any(character.islower() for character in label[1:])
        for label in LABELS
    )
    assert {case.font_size_in_points for case in LABEL_CASES} == set(FONT_SIZES_IN_POINTS)
    assert any(case.is_mild_contrast for case in LABEL_CASES)
    assert any(not case.is_mild_contrast for case in LABEL_CASES)


def test_evaluation_counts_exact_folded_recall_and_unexpected_tokens() -> None:
    found = [("Enviar", BOX), ("Si", BOX), ("Gardar", BOX), ("Extra", BOX)]

    evaluated = evaluate_labels(("Enviar", "Sí", "Guardar"), found)

    assert evaluated.exact_recall == round(1 / 3, 4)
    assert evaluated.folded_recall == round(2 / 3, 4)
    assert evaluated.unexpected_tokens == 2


def test_evaluation_accepts_word_entries_emitted_for_multi_word_labels() -> None:
    found = [
        ("Delete account", BOX), ("Delete", BOX), ("account", BOX),
        ("Guardar como", BOX), ("Guardar", BOX), ("como", BOX),
    ]

    evaluated = evaluate_labels(("Delete account", "Guardar como"), found)

    assert evaluated.exact_recall == 1.0
    assert evaluated.folded_recall == 1.0
    assert evaluated.unexpected_tokens == 0


def test_evaluation_counts_each_unexpected_token_once() -> None:
    evaluated = evaluate_labels(("Send",), [("Send", BOX), ("Spam", BOX), ("Spam", BOX)])

    assert evaluated.unexpected_tokens == 1


def test_run_matrix_reports_both_modes_and_ignores_warmup() -> None:
    window = window_for(("Sí", "Enviar"))
    reader = FakeReader(
        {
            "accurate": [("Sí", BOX), ("Enviar", BOX)],
            "fast": [("Si", BOX), ("Enviar", BOX)],
        },
        ignore_per_level=1,
    )
    setup = MatrixSetup(runs=2, warm_up_runs=1, window=window, read=reader)

    summary = run_matrix(setup)

    assert summary.measured_runs == 2
    assert summary.warm_up_runs == 1
    assert summary.label_count == 2
    assert summary.languages == ("es-ES", "en-US")
    assert summary.image_width == WINDOW_WIDTH_IN_POINTS * SCALE
    assert summary.image_height == WINDOW_HEIGHT_IN_POINTS * SCALE
    assert summary.modes["accurate"].exact_recall == 1.0
    assert summary.modes["accurate"].folded_recall == 1.0
    assert summary.modes["accurate"].unexpected_tokens == 0
    assert summary.modes["fast"].exact_recall == 0.5
    assert summary.modes["fast"].folded_recall == 1.0
    assert summary.modes["fast"].unexpected_tokens == 0
    for mode in summary.modes.values():
        assert mode.median_ms >= 0
        assert mode.p95_ms >= mode.median_ms
    assert len(reader.calls) == len(MODES) * (1 + 2)
    assert {call[4] for call in reader.calls} == set(MODES)
    assert all(call[0] is window.image for call in reader.calls)
    assert all(call[1] == ("es-ES", "en-US") for call in reader.calls)
    assert all(call[2] == 0.4 and call[3] == 8 for call in reader.calls)


@pytest.mark.parametrize("arguments", [["--runs", "1"], ["--runs", "1", "--json"]])
def test_cli_prints_concise_json_for_both_modes(arguments: list[str],
                                                capsys: pytest.CaptureFixture[str]) -> None:
    window = window_for(("Send", "Enviar"))
    reader = FakeReader({"accurate": [("Send", BOX), ("Enviar", BOX)], "fast": [("Send", BOX)]})
    setup = MatrixSetup(runs=2, warm_up_runs=0, window=window, read=reader)

    status = main(arguments, setup=setup)

    assert status == 0
    report = json.loads(capsys.readouterr().out)
    assert report["measured_runs"] == 1
    assert report["warm_up_runs"] == 0
    assert report["label_count"] == 2
    assert set(report["modes"]) == {"accurate", "fast"}
    assert report["modes"]["accurate"]["exact_recall"] == 1.0
    assert report["modes"]["fast"]["folded_recall"] == 0.5
    assert "expected_labels" not in report
    for mode in report["modes"].values():
        assert set(mode) == {"exact_recall", "folded_recall", "unexpected_tokens", "median_ms", "p95_ms"}


@pytest.mark.parametrize("runs,warm_up_runs", [(0, 0), (1, -1)])
def test_invalid_run_counts_are_rejected(runs: int, warm_up_runs: int) -> None:
    window = window_for()
    reader = FakeReader({"accurate": [], "fast": []})

    with pytest.raises(ValueError):
        measure_matrix(window, MatrixSetup(runs=runs, warm_up_runs=warm_up_runs, window=window, read=reader))

    assert reader.calls == []


def test_empty_expected_labels_are_rejected() -> None:
    window = window_for(())
    reader = FakeReader({"accurate": [], "fast": []})

    with pytest.raises(ValueError):
        measure_matrix(window, MatrixSetup(runs=1, warm_up_runs=0, window=window, read=reader))

    assert reader.calls == []


def test_cli_rejects_zero_runs_before_reading() -> None:
    window = window_for()
    reader = FakeReader({"accurate": [], "fast": []})
    setup = MatrixSetup(window=window, read=reader)

    with pytest.raises(SystemExit):
        main(["--runs", "0"], setup=setup)

    assert reader.calls == []
