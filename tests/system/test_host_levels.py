from __future__ import annotations

import inspect
import subprocess
import sys
from pathlib import Path

import pytest

from runtime.host import levels, recognition

ROOT = Path(__file__).resolve().parent.parent.parent
LABEL = ("Send", [0.1, 0.2, 0.3, 0.4])
OTHER_LABEL = ("Cancel", [0.5, 0.6, 0.2, 0.1])
NEUTRAL_NAMES = ("Label", "UI_LEVEL", "FAST_LEVEL", "ACCURATE_LEVEL", "RecognitionPass",
                 "ImageDecoder", "TextReader", "recognize_levels")
IMPORT_CHECK = """
import importlib, sys
importlib.import_module("runtime.host.base")
importlib.import_module("runtime.host.mac")
if "runtime.host.recognition" in sys.modules:
    print("runtime.host.recognition")
    raise SystemExit(1)
if "runtime.host.levels" not in sys.modules:
    print("missing runtime.host.levels")
    raise SystemExit(1)
"""


class FakePass:
    def __init__(self, answers: dict[str, list[tuple[str, list[float]]]]) -> None:
        self.answers = answers
        self.levels: list[str] = []

    def __call__(self, level: str) -> list[tuple[str, list[float]]]:
        self.levels.append(level)
        return list(self.answers.get(level, []))


def test_neutral_levels_and_types_are_re_exported_by_recognition() -> None:
    mismatched = [name for name in NEUTRAL_NAMES if getattr(levels, name) is not getattr(recognition, name)]

    assert mismatched == []


def test_recognition_levels_have_the_expected_values() -> None:
    assert levels.UI_LEVEL == "ui"
    assert levels.FAST_LEVEL == "fast"
    assert levels.ACCURATE_LEVEL == "accurate"


def test_text_reader_protocol_defaults_to_the_ui_level() -> None:
    parameter = inspect.signature(levels.TextReader.__call__).parameters["level"]

    assert parameter.default == levels.UI_LEVEL


def test_importing_host_interfaces_does_not_load_the_recognition_adapter() -> None:
    result = subprocess.run([sys.executable, "-c", IMPORT_CHECK], cwd=ROOT,
                            capture_output=True, text=True)

    assert result.returncode == 0, result.stdout.strip() or result.stderr.strip()


def test_ui_level_runs_fast_once_when_it_finds_a_usable_label() -> None:
    pass_for_level = FakePass({"fast": [LABEL], "accurate": [OTHER_LABEL]})

    labels = levels.recognize_levels("ui", pass_for_level)

    assert labels == [LABEL]
    assert pass_for_level.levels == ["fast"]


def test_ui_level_falls_back_to_accurate_when_fast_finds_nothing() -> None:
    pass_for_level = FakePass({"fast": [], "accurate": [LABEL]})

    labels = levels.recognize_levels("ui", pass_for_level)

    assert labels == [LABEL]
    assert pass_for_level.levels == ["fast", "accurate"]


@pytest.mark.parametrize("unusable", [
    (" ", [0.1, 0.2, 0.3, 0.4]),
    ("Send", [0.1, 0.2, 0.0, 0.4]),
    ("Send", [0.1, 0.2, 0.3, 0.0]),
])
def test_ui_level_treats_missing_text_or_size_as_not_usable(unusable: tuple[str, list[float]]) -> None:
    pass_for_level = FakePass({"fast": [unusable], "accurate": [LABEL]})

    labels = levels.recognize_levels("ui", pass_for_level)

    assert labels == [LABEL]
    assert pass_for_level.levels == ["fast", "accurate"]


def test_explicit_fast_level_runs_only_fast_without_falling_back() -> None:
    pass_for_level = FakePass({"fast": [], "accurate": [LABEL]})

    labels = levels.recognize_levels("fast", pass_for_level)

    assert labels == []
    assert pass_for_level.levels == ["fast"]


def test_explicit_accurate_level_runs_only_accurate() -> None:
    pass_for_level = FakePass({"fast": [LABEL], "accurate": [OTHER_LABEL]})

    labels = levels.recognize_levels("accurate", pass_for_level)

    assert labels == [OTHER_LABEL]
    assert pass_for_level.levels == ["accurate"]


def test_an_unknown_recognition_level_is_rejected() -> None:
    pass_for_level = FakePass({})

    with pytest.raises(ValueError):
        levels.recognize_levels("best", pass_for_level)

    assert pass_for_level.levels == []
