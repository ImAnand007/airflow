from __future__ import annotations

import numpy as np
import pytest

from runtime.hush import LONGEST_STOP_IN_SECONDS, StopListener
from runtime.phase import LongPhase
from runtime.stopflag import StopFlag
from transcription.base import CHUNK, SR
from transcription.cohere import Transcript, _AgreedStream
from transcription.parakeet_stream import _ScreenStream, _Stream

LOUD = np.full(CHUNK, 0.2, dtype=np.float32)
QUIET = np.zeros(CHUNK, dtype=np.float32)


class Decoder:
    max_samples = int(SR * LONGEST_STOP_IN_SECONDS)
    hop = 2 * CHUNK
    lang = "en"

    def __init__(self, stream_type: type[_Stream]) -> None:
        self.samples: list[int] = []
        self._stream_type = stream_type

    def stream(self) -> _Stream:
        return self._stream_type(self)

    def decode(self, audio: np.ndarray, screen: object = None) -> Transcript:
        self.samples.append(len(audio))
        return Transcript("stop", [])


@pytest.mark.parametrize("stream_type", [_ScreenStream, _AgreedStream])
def test_a_stop_decodes_only_the_complete_utterance(stream_type: type[_Stream]) -> None:
    backend, phase, stop = Decoder(stream_type), LongPhase(), StopFlag()
    listener = StopListener(backend, phase, stop)
    with phase.held():
        for _ in range(12):
            listener.hear(LOUD, True)
        assert not backend.samples
        listener.hear(QUIET, False)

    assert backend.samples == [12 * CHUNK]
    assert stop.is_set()


@pytest.mark.parametrize("stream_type", [_ScreenStream, _AgreedStream])
def test_overlong_speech_does_not_spend_any_model_calls(stream_type: type[_Stream]) -> None:
    backend, phase, stop = Decoder(stream_type), LongPhase(), StopFlag()
    listener = StopListener(backend, phase, stop)
    with phase.held():
        for _ in range(backend.max_samples // CHUNK + 1):
            listener.hear(LOUD, True)
        listener.hear(QUIET, False)

    assert not backend.samples
    assert not stop.is_set()


def test_ordinary_speech_still_publishes_partial_updates() -> None:
    backend = Decoder(_ScreenStream)
    stream = backend.stream()
    assert stream.feed(np.tile(LOUD, 4))
    assert backend.samples == [4 * CHUNK]


def test_a_short_model_window_preserves_the_normal_rolling_decode() -> None:
    backend, phase, stop = Decoder(_ScreenStream), LongPhase(), StopFlag()
    backend.max_samples = 6 * CHUNK
    listener = StopListener(backend, phase, stop)
    with phase.held():
        for _ in range(12):
            listener.hear(LOUD, True)
        listener.hear(QUIET, False)

    assert backend.samples == [4 * CHUNK] + [6 * CHUNK] * 4
