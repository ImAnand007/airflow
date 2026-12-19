from __future__ import annotations

import gc
import threading
import weakref

import numpy as np
import pytest

from tests.support.observed_lock import ObservedLock
from transcription.base import SR
from transcription.bias import HotList
from transcription.parakeet import ParakeetRedecode

VOCABULARY = ["\u2581abrí", "\u2581bariloche", "\u2581bari", "loche", "hola"]


class FakeJoint:
    def __call__(self, encoder_output: object, predictor_output: object) -> object:
        raise AssertionError("the fake joint is never run")


class Result:
    def __init__(self, text: str = "hola") -> None:
        self.text = text
        self.sentences = []


class FakeModel:
    def __init__(self, generate_action=None) -> None:
        self.vocabulary = list(VOCABULARY)
        self.joint = FakeJoint()
        self.preprocessor_config = object()
        self.generate_action = generate_action

    def generate(self, mel: np.ndarray) -> list[Result]:
        if self.generate_action is not None:
            return self.generate_action(mel)
        return [Result()]


class FakeMx:
    def __init__(self) -> None:
        self.arrays = 0
        self.clears = 0

    def array(self, audio: np.ndarray) -> np.ndarray:
        self.arrays += 1
        return audio

    def clear_cache(self) -> None:
        self.clears += 1


class FakeLogMel:
    def __call__(self, audio: np.ndarray, config: object) -> np.ndarray:
        return audio


class BuildableParakeet(ParakeetRedecode):
    def _build(self) -> FakeModel:
        self.build_calls += 1
        if not self.models:
            raise AssertionError("no fake model to build")
        return self.models.pop(0)


def make_backend(models: list[FakeModel], hop: int = SR // 4, max_samples: int = SR * 20) -> BuildableParakeet:
    backend = BuildableParakeet.__new__(BuildableParakeet)
    backend.model = None
    backend.bias_joint = None
    backend._token_index = None
    backend._lock = threading.Lock()
    backend.mx = FakeMx()
    backend.get_logmel = FakeLogMel()
    backend.hop = hop
    backend.max_samples = max_samples
    backend.lang = "es"
    backend.languages = ["es", "en"]
    backend._hot = ["abrí"]
    backend._bonus = 2.0
    backend.models = list(models)
    backend.build_calls = 0
    return backend


def nonzero_audio(samples: int = 400) -> np.ndarray:
    return np.ones(samples, dtype=np.float32)


def exploding_model(error: Exception) -> FakeModel:
    def explode(mel: np.ndarray) -> list[Result]:
        raise error

    return FakeModel(generate_action=explode)


def test_a_decode_detaches_the_screen_and_keeps_the_static_cache() -> None:
    backend = make_backend([FakeModel()])
    backend.ensure()
    cached = object()
    backend.bias_joint._bias[frozenset()] = cached
    screen = backend.prepare_screen_words(["Bariloche"])
    reference = weakref.ref(screen)

    result = backend.decode(nonzero_audio(), screen)

    assert result.text == "hola"
    assert backend.bias_joint.screen is None
    assert not backend.bias_joint.screen_state
    assert backend.bias_joint._bias[frozenset()] is cached
    del screen
    gc.collect()
    assert reference() is None


def test_a_failed_decode_detaches_the_screen() -> None:
    backend = make_backend([exploding_model(RuntimeError("decode failed"))])
    backend.ensure()
    screen = backend.prepare_screen_words(["Bariloche"])

    with pytest.raises(RuntimeError, match="decode failed"):
        backend.decode(nonzero_audio(), screen)

    assert backend.bias_joint.screen is None
    assert not backend.bias_joint.screen_state


def test_finishing_a_stream_clears_its_screen_and_releases_its_hot_list() -> None:
    backend = make_backend([FakeModel()], hop=SR * 20)
    backend.ensure()
    stream = backend.stream()
    stream.prefer(["Bariloche"])
    reference = weakref.ref(stream.screen)

    stream.feed(nonzero_audio(SR // 10))
    final = stream.finish()

    assert final.text == "hola"
    assert stream.screen is None
    assert backend.bias_joint.screen is None
    gc.collect()
    assert reference() is None


def test_finishing_a_stream_clears_its_screen_when_the_decode_fails() -> None:
    backend = make_backend([exploding_model(RuntimeError("finish failed"))], hop=SR * 20)
    backend.ensure()
    stream = backend.stream()
    stream.prefer(["Bariloche"])

    stream.feed(nonzero_audio(SR // 10))
    with pytest.raises(RuntimeError, match="finish failed"):
        stream.finish()

    assert stream.screen is None
    assert backend.bias_joint.screen is None


def test_a_feed_decode_error_clears_the_stream_screen() -> None:
    backend = make_backend([exploding_model(RuntimeError("feed failed"))])
    backend.ensure()
    stream = backend.stream()
    stream.prefer(["Bariloche"])

    with pytest.raises(RuntimeError, match="feed failed"):
        stream.feed(nonzero_audio(SR // 4))

    assert stream.screen is None
    assert backend.bias_joint.screen is None


def test_prefer_after_release_prepares_labels_without_loading_the_model() -> None:
    second = FakeModel()
    backend = make_backend([FakeModel(), second])
    backend.ensure()
    wrapper_reference = weakref.ref(backend.bias_joint)
    model_reference = weakref.ref(backend.model)

    assert backend.release() is True

    gc.collect()
    assert wrapper_reference() is None
    assert model_reference() is None
    assert backend.model is None
    assert backend.bias_joint is None

    stream = backend.stream()
    stream.prefer(["Bariloche"])

    assert isinstance(stream.screen, HotList)
    assert backend.build_calls == 1
    assert backend.model is None

    seen_screens = []

    def record_screen(mel: np.ndarray) -> list[Result]:
        seen_screens.append(second.joint.screen)
        return [Result()]

    second.generate_action = record_screen
    updates = stream.feed(nonzero_audio(SR // 4))

    assert updates and updates[-1].text == "hola"
    assert backend.build_calls == 2
    assert seen_screens == [stream.screen]
    assert backend.bias_joint.screen is None


def test_release_during_a_decode_keeps_the_snapshot_and_drops_the_wrapper() -> None:
    entered = threading.Event()
    resume = threading.Event()

    def blocking_generate(mel: np.ndarray) -> list[Result]:
        entered.set()
        assert resume.wait(5)
        return [Result()]

    model = FakeModel(generate_action=blocking_generate)
    backend = make_backend([model, FakeModel()])
    backend.ensure()
    wrapper_reference = weakref.ref(backend.bias_joint)
    screen = backend.prepare_screen_words(["Bariloche"])
    results = []

    def run_decode() -> None:
        results.append(backend.decode(nonzero_audio(), screen))

    thread = threading.Thread(target=run_decode)
    thread.start()
    assert entered.wait(5)

    assert backend.release() is True
    assert backend.model is None
    assert backend.bias_joint is None

    resume.set()
    thread.join(5)

    assert not thread.is_alive()
    assert results[0].text == "hola"
    del model
    gc.collect()
    assert wrapper_reference() is None


def test_concurrent_decodes_serialize_the_shared_bias_state() -> None:
    first_entered = threading.Event()
    first_may_finish = threading.Event()
    lock = ObservedLock()
    model = FakeModel()
    backend = make_backend([model])
    backend.ensure()
    model.joint._lock = lock
    first_screen = backend.prepare_screen_words(["Bariloche"])
    second_screen = backend.prepare_screen_words(["loche"])
    results = []

    def generate(mel: np.ndarray) -> list[Result]:
        if not first_entered.is_set():
            first_entered.set()
            assert first_may_finish.wait(5)
            assert model.joint.screen is first_screen
        else:
            assert model.joint.screen is second_screen
        return [Result()]

    model.generate_action = generate
    first = threading.Thread(target=lambda: results.append(backend.decode(nonzero_audio(), first_screen)))
    first.start()
    assert first_entered.wait(5)
    second = threading.Thread(target=lambda: results.append(backend.decode(nonzero_audio(), second_screen)))
    second.start()
    assert lock.contended.wait(5)
    first_may_finish.set()
    first.join(5)
    second.join(5)

    assert len(results) == 2
    assert backend.bias_joint.screen is None


def test_digital_silence_never_loads_or_reloads_a_model() -> None:
    backend = make_backend([FakeModel(), FakeModel()])

    silence = backend.decode(np.zeros(SR, dtype=np.float32))
    assert silence.text == ""
    assert backend.build_calls == 0
    assert backend.model is None

    backend.ensure()
    backend.release()
    silence = backend.decode(np.zeros(SR, dtype=np.float32))
    assert silence.text == ""
    assert backend.build_calls == 1
    assert backend.model is None
