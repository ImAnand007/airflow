from types import SimpleNamespace

import numpy as np

from tests.transcription.test_stt_parakeet import BLOCK, FakeBackend, Result, Sentence, ramp
from transcription.parakeet_stream import _Stream


class StartsOnly(FakeBackend):
    def decode(self, audio: np.ndarray) -> Result:
        tokens = [SimpleNamespace(text=" word", start=i * 0.25) for i in range(len(audio) // BLOCK)]

        return Result(" ".join("word" for token in tokens), [Sentence(tokens)])


def test_missing_end_times_are_bounded_by_the_next_start_or_end_of_audio() -> None:
    stream = _Stream(StartsOnly())
    update = stream.feed(ramp(0, BLOCK * 2))[-1]

    assert update.word_times == [(0, 0.25), (0.25, 0.5)]
    assert not update.word_times_exact


def test_trimming_one_block_does_not_commit_the_whole_utterance() -> None:
    stream = _Stream(StartsOnly(max_samples=BLOCK * 3))
    stream.feed(ramp(0, BLOCK * 4))

    assert stream.finish().text.split() == ["word"] * 4
