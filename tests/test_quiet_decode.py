from __future__ import annotations

import threading

import numpy as np

from transcription.base import CHUNK, SR
from transcription.parakeet import ParakeetRedecode

HOP_SAMPLES = 4000


class Token:
    def __init__(self, text: str, start: float, end: float, confidence: float = 1.0) -> None:
        self.text, self.start, self.end, self.confidence = text, start, end, confidence


class Sentence:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens


class Result:
    def __init__(self, text: str, sentences: list[Sentence]) -> None:
        self.text, self.sentences = text, sentences


class FakeMx:
    def __init__(self) -> None:
        self.arrays = 0

    def array(self, audio: np.ndarray) -> np.ndarray:
        self.arrays += 1
        return audio


class FakeLogMel:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, audio: np.ndarray, config: object) -> np.ndarray:
        self.calls += 1
        return audio


class FakeModel:
    def __init__(self, result: Result) -> None:
        self.result = result
        self.preprocessor_config = object()
        self.calls = 0

    def generate(self, mel: np.ndarray) -> list[Result]:
        self.calls += 1
        return [self.result]


def parakeet_with(result: Result, hop: int = 2560, max_samples: int = SR * 20) -> ParakeetRedecode:
    backend = ParakeetRedecode.__new__(ParakeetRedecode)
    backend.model = FakeModel(result)
    backend._lock = threading.Lock()
    backend.mx = FakeMx()
    backend.get_logmel = FakeLogMel()
    backend.bias_joint = None
    backend.hop = hop
    backend.max_samples = max_samples
    backend.lang = "es"
    backend.languages = ["es", "en"]
    return backend


def hallucination() -> Result:
    return Result("So", [Sentence([Token(" So", 0.0, 0.5)])])


def test_digital_silence_decodes_to_nothing_without_calling_mlx() -> None:
    backend = parakeet_with(hallucination())

    result = backend.decode(np.zeros(SR, dtype=np.float32))

    assert (result.text, result.sentences, result.tokens) == ("", [], [])
    assert (backend.model.calls, backend.mx.arrays, backend.get_logmel.calls) == (0, 0, 0)


def test_the_smallest_nonzero_sample_still_reaches_the_model() -> None:
    backend = parakeet_with(Result("hola", []))
    audio = np.zeros(SR, dtype=np.float32)
    audio[0] = np.nextafter(np.float32(0), np.float32(1))

    result = backend.decode(audio)

    assert result.text == "hola"
    assert (backend.model.calls, backend.mx.arrays, backend.get_logmel.calls) == (1, 1, 1)


def test_zero_windows_in_a_stream_never_reach_the_model_or_emit_words() -> None:
    backend = parakeet_with(hallucination())
    stream = backend.stream()
    updates = []

    for offset in range(0, SR, CHUNK):
        updates += stream.feed(np.zeros(min(CHUNK, SR - offset), dtype=np.float32))

    final = stream.finish()

    assert updates and all(update.text == "" and update.words == [] for update in updates)
    assert (final.time, final.text, final.words, final.word_times) == (1.0, "", [], [])
    assert (backend.model.calls, backend.mx.arrays, backend.get_logmel.calls) == (0, 0, 0)


def test_zero_windows_keep_the_committed_words_and_their_times() -> None:
    backend = parakeet_with(Result("hola", [Sentence([Token(" hola", 0.0, 0.25)])]),
                            hop=HOP_SAMPLES, max_samples=HOP_SAMPLES)
    stream = backend.stream()

    first = stream.feed(np.ones(HOP_SAMPLES, dtype=np.float32))
    after_silence = stream.feed(np.zeros(HOP_SAMPLES, dtype=np.float32))
    after_more_silence = stream.feed(np.zeros(HOP_SAMPLES, dtype=np.float32))
    final = stream.finish()

    assert first[-1].text == "hola"
    assert after_silence[-1].text == "hola"
    assert after_more_silence[-1].text == "hola"
    assert final.text == "hola"
    assert [name for name, _ in final.words] == ["hola"]
    assert final.word_times == [(0.0, 0.25)]
    assert final.word_times_exact
    assert backend.model.calls == 1


def test_a_stream_window_with_one_nonzero_sample_is_still_decoded() -> None:
    backend = parakeet_with(Result("hola", []))
    stream = backend.stream()
    stream.feed(np.zeros(3 * CHUNK, dtype=np.float32))
    audio = np.zeros(CHUNK, dtype=np.float32)
    audio[0] = np.nextafter(np.float32(0), np.float32(1))

    updates = stream.feed(audio)

    assert [update.text for update in updates] == ["hola"]
    assert backend.model.calls == 1
