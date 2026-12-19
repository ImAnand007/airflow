from __future__ import annotations

import inspect
from collections.abc import Sequence

import pytest

from runtime.host import recognition

LABEL = ("Send", [0.1, 0.2, 0.3, 0.4])
OTHER_LABEL = ("Cancel", [0.5, 0.6, 0.2, 0.1])


class FakePass:
    def __init__(self, answers: dict[str, list[tuple[str, list[float]]]]) -> None:
        self.answers = answers
        self.levels: list[str] = []

    def __call__(self, level: str) -> list[tuple[str, list[float]]]:
        self.levels.append(level)
        return list(self.answers.get(level, []))


class FakeDecoder:
    def __init__(self, image: object | None) -> None:
        self.image = image
        self.calls = 0

    def __call__(self, encoded: bytes) -> object | None:
        self.calls += 1
        assert encoded == b"image"
        return self.image


class RecordingReader:
    def __init__(self) -> None:
        self.calls: list[tuple[object, Sequence[str] | None, float, int, str]] = []

    def __call__(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                 max_words_per_line: int = 8, level: str = "ui") -> list[tuple[str, list[float]]]:
        self.calls.append((image, languages, min_confidence, max_words_per_line, level))
        return [LABEL]


def test_ui_level_runs_fast_once_when_it_finds_a_usable_label() -> None:
    pass_for_level = FakePass({"fast": [LABEL], "accurate": [OTHER_LABEL]})

    labels = recognition.recognize_levels("ui", pass_for_level)

    assert labels == [LABEL]
    assert pass_for_level.levels == ["fast"]


def test_ui_level_falls_back_to_accurate_when_fast_finds_nothing() -> None:
    pass_for_level = FakePass({"fast": [], "accurate": [LABEL]})

    labels = recognition.recognize_levels("ui", pass_for_level)

    assert labels == [LABEL]
    assert pass_for_level.levels == ["fast", "accurate"]


@pytest.mark.parametrize("unusable", [
    (" ", [0.1, 0.2, 0.3, 0.4]),
    ("Send", [0.1, 0.2, 0.0, 0.4]),
    ("Send", [0.1, 0.2, 0.3, 0.0]),
])
def test_ui_level_treats_missing_text_or_size_as_not_usable(unusable: tuple[str, list[float]]) -> None:
    pass_for_level = FakePass({"fast": [unusable], "accurate": [LABEL]})

    labels = recognition.recognize_levels("ui", pass_for_level)

    assert labels == [LABEL]
    assert pass_for_level.levels == ["fast", "accurate"]


def test_explicit_fast_level_runs_only_fast_without_falling_back() -> None:
    pass_for_level = FakePass({"fast": [], "accurate": [LABEL]})

    labels = recognition.recognize_levels("fast", pass_for_level)

    assert labels == []
    assert pass_for_level.levels == ["fast"]


def test_explicit_accurate_level_runs_only_accurate() -> None:
    pass_for_level = FakePass({"fast": [LABEL], "accurate": [OTHER_LABEL]})

    labels = recognition.recognize_levels("accurate", pass_for_level)

    assert labels == [OTHER_LABEL]
    assert pass_for_level.levels == ["accurate"]


def test_an_unknown_recognition_level_is_rejected() -> None:
    pass_for_level = FakePass({})

    with pytest.raises(ValueError):
        recognition.recognize_levels("best", pass_for_level)

    assert pass_for_level.levels == []


def test_read_text_defaults_to_the_ui_policy() -> None:
    default_level = inspect.signature(recognition.read_text).parameters["level"].default

    assert default_level == "ui"


def test_recognize_lines_keeps_accurate_without_a_fallback_pass() -> None:
    decoder = FakeDecoder(object())
    reader = RecordingReader()

    labels = recognition.recognize_lines(b"image", decode=decoder, read=reader)

    assert labels == [LABEL]
    assert len(reader.calls) == 1
    image, _, _, max_words_per_line, level = reader.calls[0]
    assert image is decoder.image
    assert max_words_per_line == 1
    assert level == "accurate"


def test_recognize_lines_reads_nothing_when_the_image_cannot_be_decoded() -> None:
    reader = RecordingReader()

    labels = recognition.recognize_lines(b"image", decode=FakeDecoder(None), read=reader)

    assert labels == []
    assert reader.calls == []
