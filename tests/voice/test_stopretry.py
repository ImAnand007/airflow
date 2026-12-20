from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pytest

from runtime.hush import StopListener
from runtime.phase import LongPhase
from runtime.stopflag import StopFlag
from transcription.base import CHUNK, SR
from transcription.cohere import Transcript
from transcription.parakeet_stream import _ScreenStream


class RetryBackend:
    max_samples = 20 * SR
    hop = CHUNK * 2
    lang = "en"

    def __init__(self, first: str, alternative: str) -> None:
        self.first = first
        self.alternative = alternative
        self.retries = 0
        self.on_retry: Callable[[], None] | None = None

    def stream(self) -> _ScreenStream:
        return _ScreenStream(self)

    def decode(self, audio: np.ndarray, screen: object = None) -> Transcript:
        return Transcript(self.first, [])

    def retry_stop(self, audio: np.ndarray, words: tuple[str, ...]) -> str:
        assert len(audio) == 6 * CHUNK
        assert "stop" in words and "pará" in words
        self.retries += 1
        if self.on_retry:
            self.on_retry()

        return self.alternative


def _hear(backend: RetryBackend, stop: StopFlag) -> None:
    phase = LongPhase()
    listener = StopListener(backend, phase, stop)
    with phase.held():
        for _ in range(6):
            listener.hear(np.full(CHUNK, 0.2, dtype=np.float32), True)
        listener.hear(np.zeros(CHUNK, dtype=np.float32), False)


@pytest.mark.parametrize("alternative", ["stop", "stani", "Állj azonnal!"])
def test_short_misses_can_only_trigger_a_known_stop(alternative: str) -> None:
    backend, stop = RetryBackend("Álj azonnal", alternative), StopFlag()
    _hear(backend, stop)
    assert stop.is_set() and backend.retries == 1


@pytest.mark.parametrize("first", [
    "", "no", "don't stop", "stop the music", "stop", "stop now", "hello world", "stop music", "bus stop",
])
def test_do_not_retry_silence_negations_or_known_stops(first: str) -> None:
    backend, stop = RetryBackend(first, "stop"), StopFlag()
    _hear(backend, stop)
    assert backend.retries == 0
    assert stop.is_set() == (first in {"stop", "stop now"})


def test_a_retry_never_dispatches_a_different_command() -> None:
    backend, stop = RetryBackend("unknown", "stop the music"), StopFlag()
    _hear(backend, stop)
    assert backend.retries == 1 and not stop.is_set()


def test_a_cancelled_retry_cannot_stop_a_newer_command() -> None:
    backend, stop = RetryBackend("unknown", "stop"), StopFlag()

    def cancel() -> None:
        stop.set()
        stop.clear()

    backend.on_retry = cancel
    _hear(backend, stop)
    assert backend.retries == 1 and not stop.is_set()


def test_normal_command_stream_has_no_stop_retry() -> None:
    backend = RetryBackend("unknown", "stop")
    stream = backend.stream()
    stream.feed(np.full(CHUNK * 6, 0.2, dtype=np.float32))
    stream.finish()
    assert stream.retry_stop(("stop",)) == ""
    assert backend.retries == 0


def test_stop_retry_is_consumed_once() -> None:
    backend = RetryBackend("unknown", "stop")
    stream = backend.stream()
    stream.defer_until_finish(backend.max_samples)
    stream.feed(np.full(CHUNK * 6, 0.2, dtype=np.float32))
    words = ("pará", "stop")
    assert stream.retry_stop(words) == ""
    stream.finish()
    assert stream.retry_stop(words) == "stop"
    assert stream.retry_stop(words) == ""
    assert backend.retries == 1
