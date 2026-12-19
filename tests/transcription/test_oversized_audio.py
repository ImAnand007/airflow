from __future__ import annotations

import numpy as np
import pytest

from tests.transcription.test_stt_parakeet import BLOCK, FakeBackend, ramp
from transcription.base import SR
from transcription.cohere import _AgreedStream
from transcription.parakeet import _Stream

MAX_SAMPLES = 16000


def expected_words(count: int) -> list[str]:
    return [f"w{index}" for index in range(count)]


def expected_times(count: int) -> list[tuple[float, float]]:
    return [
        (round(index * BLOCK / SR, 3), round((index + 1) * BLOCK / SR, 3))
        for index in range(count)
    ]


def test_an_oversized_first_chunk_keeps_every_word_in_order_with_times() -> None:
    backend = FakeBackend()
    stream = _Stream(backend)

    updates = stream.feed(ramp(0, MAX_SAMPLES * 2))
    final = stream.finish()

    words = expected_words(8)
    assert final.text == " ".join(words)
    assert [word for word, _ in final.words] == words
    assert final.word_times == expected_times(8)
    assert [update.time for update in updates] == [1.0, 2.0]
    assert [update.seq for update in updates] == [1, 2]
    assert backend.calls == 2


def test_a_chunk_longer_than_the_window_keeps_the_committed_head() -> None:
    backend = FakeBackend()
    stream = _Stream(backend)

    updates = stream.feed(ramp(0, MAX_SAMPLES + BLOCK))
    final = stream.finish()

    words = expected_words(5)
    assert final.text == " ".join(words)
    assert [word for word, _ in final.words] == words
    assert final.word_times == expected_times(5)
    assert [update.time for update in updates] == [1.0, 1.25]
    assert [update.seq for update in updates] == [1, 2]


def test_stale_pending_words_are_decoded_before_the_buffer_trims_them() -> None:
    backend = FakeBackend(hop=BLOCK * 2)
    stream = _Stream(backend)
    stream.feed(ramp(0, MAX_SAMPLES))
    assert stream.feed(ramp(MAX_SAMPLES, BLOCK)) == []

    updates = stream.feed(ramp(MAX_SAMPLES + BLOCK, MAX_SAMPLES))
    final = stream.finish()

    words = expected_words(9)
    assert final.text == " ".join(words)
    assert [word for word, _ in final.words] == words
    assert final.word_times == expected_times(9)
    assert [update.seq for update in updates] == [2, 3]
    assert [update.time for update in updates] == [1.25, 2.25]
    assert [word for word, _ in updates[0].words] == words[:5]


def test_empty_input_leaves_the_stream_untouched() -> None:
    backend = FakeBackend()
    stream = _Stream(backend)
    assert stream.feed(np.zeros(0, dtype=np.float32)) == []

    stream.feed(ramp(0, BLOCK))
    calls = backend.calls
    last = stream.last
    assert stream.feed(np.zeros(0, dtype=np.float32)) == []
    assert stream.total == BLOCK
    assert backend.calls == calls
    assert stream.last is last


def test_audio_after_an_oversized_chunk_still_waits_for_a_hop() -> None:
    backend = FakeBackend()
    stream = _Stream(backend)
    stream.feed(ramp(0, MAX_SAMPLES * 2))
    calls = backend.calls

    assert stream.feed(ramp(MAX_SAMPLES * 2, backend.hop // 2)) == []
    assert backend.calls == calls
    assert len(stream.feed(ramp(MAX_SAMPLES * 2 + backend.hop // 2, backend.hop // 2))) == 1


def test_a_streaming_subclass_decodes_oversized_chunks_through_its_override() -> None:
    backend = FakeBackend()
    stream = _AgreedStream(backend)

    updates = stream.feed(ramp(0, MAX_SAMPLES * 2))

    assert [update.seq for update in updates] == [1, 2]
    assert backend.calls == 2


@pytest.mark.parametrize("max_samples", [0, -1])
def test_a_nonpositive_window_is_refused_for_the_parakeet_stream(max_samples: int) -> None:
    with pytest.raises(ValueError, match="max_samples"):
        _Stream(FakeBackend(max_samples=max_samples))


@pytest.mark.parametrize("max_samples", [0, -1])
def test_a_nonpositive_window_is_refused_for_the_cohere_stream(max_samples: int) -> None:
    with pytest.raises(ValueError, match="max_samples"):
        _AgreedStream(FakeBackend(max_samples=max_samples))
