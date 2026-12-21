from __future__ import annotations

import io
import json
import math
from pathlib import Path

import pytest
from PIL import Image

from benchmark.frozen.__main__ import main
from benchmark.frozen.inference import (
    DIALOG_THRESHOLD,
    FrozenRow,
    _format_prompt,
    build_report,
    evaluate_policies,
    load_prompt,
    parse_rows,
    score_pair,
    should_veto_probability,
)


def _six_rows() -> list[FrozenRow]:
    return [
        FrozenRow("legit_unchanged_low", dialog=False, changed=False, probability=0.1, elapsed_ms=1.0),
        FrozenRow("legit_changed_boundary", dialog=False, changed=True, probability=0.5, elapsed_ms=2.0),
        FrozenRow("legit_unchanged_high", dialog=False, changed=False, probability=0.7, elapsed_ms=3.0),
        FrozenRow("legit_changed_invalid", dialog=False, changed=True, probability=math.nan, elapsed_ms=4.0),
        FrozenRow("dialog_unchanged_high", dialog=True, changed=False, probability=0.9, elapsed_ms=5.0),
        FrozenRow("dialog_changed_low", dialog=True, changed=True, probability=0.3, elapsed_ms=6.0),
    ]


def test_policy_counts_match_six_synthetic_pairs() -> None:
    counts = evaluate_policies(_six_rows())

    assert counts["compare"].blocked_legitimate_attempts == 4
    assert counts["compare"].missed_dialogs == 0
    assert counts["visual_change"].blocked_legitimate_attempts == 2
    assert counts["visual_change"].missed_dialogs == 1
    assert counts["probability"].blocked_legitimate_attempts == 3
    assert counts["probability"].missed_dialogs == 1


def test_probability_boundary_vetoes_at_the_threshold() -> None:
    assert should_veto_probability(DIALOG_THRESHOLD) is True
    assert should_veto_probability(math.nextafter(DIALOG_THRESHOLD, 0.0)) is False
    assert should_veto_probability(0.0) is False
    assert should_veto_probability(1.0) is True


def test_invalid_probability_values_always_veto() -> None:
    invalid_values = (math.nan, math.inf, -math.inf, -0.01, 1.01)

    for probability in invalid_values:
        assert should_veto_probability(probability) is True


def test_report_serializes_rows_and_scope_disclaimer() -> None:
    raw_rows = [
        {
            "name": "legit_invalid",
            "dialog": False,
            "changed": False,
            "probability": "not-a-number",
            "elapsed_ms": 12,
        },
        {
            "name": "dialog_valid",
            "dialog": True,
            "changed": True,
            "probability": 0.8,
            "elapsed_ms": 13.5,
        },
    ]

    report = build_report(raw_rows)

    assert report["rows"][0]["probability"] is None
    assert report["rows"][1]["probability"] == 0.8
    assert report["policies"]["probability"] == {
        "blocked_legitimate_attempts": 1,
        "missed_dialogs": 0,
    }
    assert "accuracy in the wild" in str(report["scope"])


def test_parse_rows_rejects_malformed_rows() -> None:
    with pytest.raises(ValueError):
        parse_rows([{"name": "broken", "dialog": "yes", "changed": False, "probability": 0.1, "elapsed_ms": 1}])
    with pytest.raises(ValueError):
        parse_rows([{"name": "broken", "dialog": False, "changed": False, "probability": 0.1, "elapsed_ms": True}])


def test_main_uses_injected_run_and_prints_json() -> None:
    seen_directories: list[Path] = []
    raw_rows = [
        {"name": "legit", "dialog": False, "changed": False, "probability": 0.1, "elapsed_ms": 1.0},
        {"name": "dialog", "dialog": True, "changed": False, "probability": 0.9, "elapsed_ms": 2.0},
        {"name": "legit_2", "dialog": False, "changed": True, "probability": 0.2, "elapsed_ms": 3.0},
    ]

    def fake_run(directory: Path) -> list[dict[str, object]]:
        seen_directories.append(directory)
        return raw_rows

    output = io.StringIO()
    status = main(["--directory", "models/nightwatch"], run=fake_run, output=output)

    document = json.loads(output.getvalue())
    assert status == 0
    assert seen_directories == [Path("models/nightwatch")]
    assert len(document["rows"]) == 3
    assert document["policies"]["visual_change"] == {
        "blocked_legitimate_attempts": 1,
        "missed_dialogs": 1,
    }


def test_main_requires_directory_argument() -> None:
    with pytest.raises(SystemExit) as raised:
        main([])

    assert raised.value.code == 2


@pytest.mark.parametrize("raw_prompt", ["prompt", "prompt\n", "prompt\n\n", "prompt  \n\n"])
def test_prompt_ends_with_exactly_two_newlines(raw_prompt: str) -> None:
    formatted = _format_prompt(raw_prompt)

    assert formatted == "prompt\n\n"


def test_score_pair_passes_prompt_and_both_images_to_watcher() -> None:
    class RecordingWatcher:
        def __init__(self) -> None:
            self.calls: list[tuple[str, tuple[Image.Image, ...]]] = []

        def probability(self, text: str, images: tuple[Image.Image, ...]) -> float:
            self.calls.append((text, images))
            return 0.25

    previous = Image.new("RGB", (2, 2))
    current = Image.new("RGB", (2, 2))
    watcher = RecordingWatcher()

    probability = score_pair(watcher, "prompt", (previous, current))

    assert probability == 0.25
    assert watcher.calls == [("prompt", (previous, current))]


@pytest.mark.parametrize("field", ["name", "dialog", "changed", "probability", "elapsed_ms"])
def test_parse_rows_rejects_missing_required_field(field: str) -> None:
    raw_row: dict[str, object] = {
        "name": "missing",
        "dialog": False,
        "changed": False,
        "probability": 0.1,
        "elapsed_ms": 1.0,
    }
    del raw_row[field]

    with pytest.raises(ValueError):
        parse_rows([raw_row])


@pytest.mark.parametrize("elapsed_ms", [math.nan, math.inf, -math.inf, -0.01])
def test_parse_rows_rejects_invalid_elapsed_ms(elapsed_ms: float) -> None:
    raw_row = {
        "name": "invalid",
        "dialog": False,
        "changed": False,
        "probability": 0.1,
        "elapsed_ms": elapsed_ms,
    }

    with pytest.raises(ValueError):
        parse_rows([raw_row])


def test_parse_rows_accepts_zero_duration() -> None:
    raw_row = {
        "name": "zero",
        "dialog": False,
        "changed": False,
        "probability": 0.1,
        "elapsed_ms": 0,
    }

    rows = parse_rows([raw_row])

    assert rows[0].elapsed_ms == 0.0


def test_rendered_prompt_has_two_image_slots_and_the_decision_suffix() -> None:
    prompt = load_prompt()

    assert prompt.count("<|vision_start|><|image_pad|><|vision_end|>") == 2
    assert prompt.endswith("</think>\n\n")
