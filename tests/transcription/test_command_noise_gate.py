import threading
from types import SimpleNamespace

import numpy as np

from transcription.base import SR, Update
from transcription.parakeet import ParakeetRedecode


def command() -> SimpleNamespace:
    tokens = [SimpleNamespace(text=" abrí", start=0.0, end=0.25, confidence=1.0),
              SimpleNamespace(text=" finder", start=0.25, end=0.5, confidence=1.0)]
    return SimpleNamespace(text="abrí finder", sentences=[SimpleNamespace(tokens=tokens)])


class FakeMx:
    def __init__(self) -> None:
        self.arrays = 0

    def array(self, audio: np.ndarray) -> np.ndarray:
        self.arrays += 1
        return audio


def log_mel(audio: np.ndarray, config: object) -> np.ndarray:
    return audio


class FakeModel:
    def __init__(self, result: SimpleNamespace) -> None:
        self.result, self.received, self.calls = result, [], 0
        self.preprocessor_config = object()

    def generate(self, mel: np.ndarray) -> list[SimpleNamespace]:
        self.calls += 1
        self.received.append(mel)
        return [self.result]


def parakeet_with(result: SimpleNamespace) -> ParakeetRedecode:
    backend = ParakeetRedecode.__new__(ParakeetRedecode)
    backend.model, backend._lock = FakeModel(result), threading.Lock()
    backend.mx, backend.get_logmel = FakeMx(), log_mel
    backend.bias_joint, backend.hop, backend.max_samples = None, 2560, SR * 20
    backend.lang, backend.languages = "es", ["es", "en"]
    return backend


def noise(samples: int) -> np.ndarray:
    return np.random.default_rng(42).standard_normal(samples).astype(np.float32) * 0.02


def tone(samples: int, frequency: float = 440, scale: float = 0.2) -> np.ndarray:
    times = np.arange(samples, dtype=np.float32) / SR
    return (scale * np.sin(2 * np.pi * frequency * times)).astype(np.float32)


def harmonic_mixture(samples: int, scale: float = 1.0) -> np.ndarray:
    tones = ((0.12, 300), (0.06, 600), (0.03, 900))
    return sum(scale * amplitude * tone(samples, frequency, 1.0) for amplitude, frequency in tones)


def feed_all(stream, audio: np.ndarray, chunk: int = 1280) -> list[Update]:
    updates: list[Update] = []
    for offset in range(0, len(audio), chunk):
        updates += stream.feed(audio[offset:offset + chunk])
    return updates


def test_sustained_gaussian_noise_produces_no_nonempty_update_or_model_call() -> None:
    backend = parakeet_with(command())
    stream = backend.command_stream()
    updates = feed_all(stream, noise(10400))
    final = stream.finish()

    assert all(update.text == "" and update.words == [] for update in updates)
    assert (final.text, final.words) == ("", [])
    assert (backend.model.calls, backend.mx.arrays) == (0, 0)


def test_a_sustained_pure_tone_is_treated_as_an_empty_decode() -> None:
    backend = parakeet_with(command())
    stream = backend.command_stream()

    updates = feed_all(stream, tone(8000))
    final = stream.finish()

    assert updates and all(update.text == "" and update.words == [] for update in updates)
    assert (final.text, backend.model.calls) == ("", 0)


def test_noise_followed_by_a_harmonic_mixture_decodes_all_samples() -> None:
    backend = parakeet_with(command())
    stream = backend.command_stream()
    noise_audio, mixture = noise(10400), harmonic_mixture(6400)

    before = feed_all(stream, noise_audio)
    after = feed_all(stream, mixture)
    final = stream.finish()

    assert all(update.text == "" for update in before)
    assert any(update.text for update in after)
    assert final.text == "abrí finder"
    assert backend.model.calls > 0
    assert np.array_equal(backend.model.received[-1], np.concatenate([noise_audio, mixture]))


def test_a_short_intentional_command_passes_below_the_gate_duration() -> None:
    backend = parakeet_with(command())
    stream = backend.command_stream()
    updates = feed_all(stream, tone(3200))
    final = stream.finish()

    assert updates == []
    assert (final.text, backend.model.calls) == ("abrí finder", 1)


def test_a_very_quiet_harmonic_mixture_still_decodes() -> None:
    backend = parakeet_with(command())
    stream = backend.command_stream()
    feed_all(stream, harmonic_mixture(6400, 1e-5))
    final = stream.finish()

    assert (final.text, backend.model.calls > 0) == ("abrí finder", True)


def test_the_regular_stream_does_not_filter_noise() -> None:
    backend = parakeet_with(command())
    stream = backend.stream()
    feed_all(stream, noise(10400))
    final = stream.finish()

    assert (final.text, backend.model.calls > 0) == ("abrí finder", True)
