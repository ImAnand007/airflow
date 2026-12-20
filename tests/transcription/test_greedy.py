from types import SimpleNamespace

import numpy as np
import pytest

from tests.transcription.test_stt_parakeet import BLOCK, FakeBackend, Result, Sentence, Token
from transcription.cohere import whole_sentence
from transcription.greedy import Position
from transcription.parakeet import _Stream


def test_zero_duration_predictions_must_eventually_advance() -> None:
    position = Position()
    position.advance(0, 2)
    assert position.frame == 0 and position.emitted == 1
    position.advance(0, 2)
    assert position.frame == 1 and position.emitted == 0
    position.advance(0, 2)
    position.advance(3, 2)
    assert position.frame == 4 and position.emitted == 0


@pytest.mark.parametrize(("score", "expected"), [(.82, .82), (None, 0), (float("nan"), 0), (1.2, 0)])
def test_fragment_floor_is_independent_of_the_number_of_tokens(score: float | None, expected: float) -> None:
    class Decoder(FakeBackend):
        def decode(self, audio: np.ndarray) -> Result:
            pieces = [Token(" North", 0, .1, .91), Token("ern", .1, .2, score), Token(".", .2, .25, .94)]
            return Result("Northern.", [Sentence(pieces)])

    stream = _Stream(Decoder())
    stream.feed(np.ones(BLOCK, dtype=np.float32))
    assert stream.finish().token_floor == expected


@pytest.mark.parametrize("audio", [np.zeros(16000), np.ones(100), np.ones(80001), np.full(16000, np.nan)])
def test_invalid_audio_cannot_load_the_scorer(audio: np.ndarray) -> None:
    def unexpected(name: str) -> SimpleNamespace:
        raise AssertionError(name)

    listener = whole_sentence("local", make=unexpected)
    assert not listener.scores([audio], "en", ["open north", "open south"])
