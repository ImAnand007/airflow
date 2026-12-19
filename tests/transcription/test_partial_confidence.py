from __future__ import annotations

import math
from types import SimpleNamespace

import pytest

from runtime.fast import READY
from runtime.live import LiveCommand, listen
from runtime.partial_confidence import partial_confidence
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession
from tests.support.live_audio import Script
from transcription.base import Update


INVALID_CONFIDENCES = [None, float("nan"), float("inf"), float("-inf"), -0.01, 1.01, True, False,
                       "0.9", "nan", "None", 10 ** 400, -(10 ** 400)]


@pytest.mark.parametrize("words, expected", [
    ([("hello", 0.42)], 0.42),
    ([("hello", 1.0)], 1.0),
    ([("hello", 1)], 1.0),
    ([("a", 0.9), ("b", 0.25)], 0.25),
    ([("hello", 0.0)], 0.0),
    ([("hello", 0)], 0.0),
])
def test_valid_last_word_confidence_is_preserved(words: list, expected: float) -> None:
    assert partial_confidence(SimpleNamespace(words=words)) == expected


@pytest.mark.parametrize("update", [
    None,
    SimpleNamespace(),
    SimpleNamespace(words=None),
    SimpleNamespace(words="x"),
    SimpleNamespace(words=[]),
    SimpleNamespace(words=[None]),
    SimpleNamespace(words=["ab"]),
    SimpleNamespace(words=[("hello",)]),
    SimpleNamespace(words=[["hello"]]),
])
def test_missing_word_shape_reads_as_zero(update: object) -> None:
    assert partial_confidence(update) == 0.0


@pytest.mark.parametrize("confidence", INVALID_CONFIDENCES)
def test_invalid_confidence_reads_as_zero(confidence: object) -> None:
    update = SimpleNamespace(words=[("hello", confidence)])

    assert partial_confidence(update) == 0.0


def test_true_zero_confidence_is_preserved_as_positive_zero() -> None:
    score = partial_confidence(SimpleNamespace(words=[("hello", 0.0)]))

    assert score == 0.0 and math.copysign(1.0, score) > 0.0


class MalformedPartialStream:
    def __init__(self, words: list) -> None:
        self.words, self.feeds = words, 0

    def feed(self, chunk: object) -> list[Update]:
        self.feeds += 1
        if self.feeds <= 2:
            return [Update(time=1.0, text="press #2", lang="en", words=self.words)]

        return []

    def finish(self) -> Update:
        return Update(time=1.0, text="press #2", lang="en", words=[("2", 0.99)])


class MalformedBackend:
    def __init__(self, words: list) -> None:
        self.words = words

    def stream(self) -> MalformedPartialStream:
        return MalformedPartialStream(self.words)


@pytest.mark.parametrize("words", [[], [("2", None)], [("2", float("nan"))], [("2", "None")], [("2", True)],
                                   [("2", 1.5)], [("2",)], [("2", -0.2)]])
def test_no_action_fires_early_when_partial_confidence_is_unavailable(words: list) -> None:
    table = {"press #2": [(0, "press", READY, "press #2", "press #2")]}
    executor = FakeExecutor()
    live = LiveCommand(FakeSession(), executor, router=FakeRouter(table), log=lambda *_: None, decide=lambda _: None)
    observations = []

    def source():
        yield b"a"
        yield b"b"
        observations.append((dict(live.fired), live.submitted))
        yield b"c"

    try:
        reports = list(listen(source(), MalformedBackend(words), live, "en", once=True,
                              endpointer_factory=lambda: Script(["start", None, "end"])))
    finally:
        live.close()

    assert observations == [({}, 0)]
    assert [report.transcript for report in reports] == ["press #2"] and executor.ran == ["press #2"]
