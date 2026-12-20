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


def _pause(listener: StopListener) -> None:
    for chunk in (LOUD, LOUD, QUIET, QUIET, QUIET, QUIET):
        listener.hear(chunk, None)


def test_silence_can_hide_decode_time_but_never_shorten_the_pause() -> None:
    backend, phase, stop = Decoder(_ScreenStream), LongPhase(), StopFlag()
    listener = StopListener(backend, phase, stop)
    with phase.held():
        _pause(listener)
        assert backend.samples == [7 * CHUNK]
        assert not stop.is_set()
        listener.hear(QUIET, None)

    assert backend.samples == [7 * CHUNK]
    assert stop.is_set()


@pytest.mark.parametrize("ending", [LOUD, QUIET + 0.001, QUIET[:-1]])
def test_a_different_last_block_requires_the_actual_recording(ending: np.ndarray) -> None:
    backend, phase, stop = Decoder(_ScreenStream), LongPhase(), StopFlag()
    listener = StopListener(backend, phase, stop)
    with phase.held():
        _pause(listener)
        listener.hear(ending, None)
        if ending is LOUD:
            assert not stop.is_set()
            for _ in range(5):
                listener.hear(QUIET, None)

    actual = 6 * CHUNK + len(ending) + (5 * CHUNK if ending is LOUD else 0)
    assert backend.samples == [7 * CHUNK, actual]
    assert stop.is_set()


def test_a_new_cancellation_invalidates_the_prepared_stop() -> None:
    backend, phase, stop = Decoder(_ScreenStream), LongPhase(), StopFlag()
    listener = StopListener(backend, phase, stop)
    with phase.held():
        _pause(listener)
        stop.set()
        stop.clear()
        listener.hear(QUIET, None)

    assert backend.samples == [7 * CHUNK]
    assert not stop.is_set()


def test_room_noise_does_not_trigger_speculative_work() -> None:
    backend, phase, stop = Decoder(_ScreenStream), LongPhase(), StopFlag()
    listener = StopListener(backend, phase, stop)
    with phase.held():
        for chunk in (LOUD, LOUD, *([QUIET + 0.001] * 4)):
            listener.hear(chunk, None)
        assert not backend.samples
        listener.hear(QUIET + 0.001, None)

    assert backend.samples == [7 * CHUNK]
    assert stop.is_set()


def test_resumed_speech_can_turn_a_stop_into_a_longer_request() -> None:
    class ContinuedRequest(Decoder):
        def decode(self, audio: np.ndarray, screen: object = None) -> Transcript:
            self.samples.append(len(audio))
            return Transcript("stop" if len(audio) == 7 * CHUNK else "stop the music", [])

    backend, phase, stop = ContinuedRequest(_ScreenStream), LongPhase(), StopFlag()
    listener = StopListener(backend, phase, stop)
    with phase.held():
        _pause(listener)
        _pause(listener)
        listener.hear(QUIET, None)

    assert backend.samples == [7 * CHUNK, 13 * CHUNK]
    assert not stop.is_set()
