import threading

import numpy as np
import pytest

from runtime import capacity, vision
from runtime.service import _load_models_together
from transcription import second, whisper
from transcription.local import cached_model


def test_a_cache_miss_never_retries_online() -> None:
    attempts = []

    def missing(name: str, *, local_files_only: bool) -> str:
        attempts.append((name, local_files_only))
        raise FileNotFoundError(name)

    with pytest.raises(FileNotFoundError):
        cached_model("example/model", missing)

    assert attempts == [("example/model", True)]


def test_whisper_denial_returns_empty_text_before_inference() -> None:
    def unexpected_inference(*args: object, **kwargs: object) -> None:
        pytest.fail("Whisper ran on a medium Mac")

    audio = [np.zeros(8000, dtype=np.float32)]
    medium = capacity.settings(lambda: 16 * capacity.GIGABYTE)

    assert whisper.transcribe(audio, "es", run=unexpected_inference, policy=medium) == ""
    assert whisper.transcribe(audio, "es", run=unexpected_inference, policy=medium) == ""


def test_a_small_mac_skips_pointing_before_inspecting_the_image() -> None:
    small = capacity.settings(lambda: 8 * capacity.GIGABYTE)

    assert vision.locate(object(), "icon", policy=small) is None


@pytest.mark.parametrize("torch_installed", [True, False])
def test_unknown_memory_skips_both_kinds_of_second_hearing(torch_installed: bool) -> None:
    policy = capacity.settings(lambda: None)
    opinion = second.from_config(lambda text, language: False, torch_installed, policy)

    assert opinion._order() == []
    assert opinion.better([object()], "", "en") is None


def test_medium_macs_skip_the_whole_sentence_fallback_without_torch() -> None:
    medium = capacity.settings(lambda: 16 * capacity.GIGABYTE)
    opinion = second.from_config(lambda text, language: False, False, medium)

    assert opinion._order() == []


def test_serial_startup_loads_each_core_model_on_the_callers_thread() -> None:
    small = capacity.settings(lambda: 8 * capacity.GIGABYTE)
    loaders = [(name, threading.get_ident) for name in ("selector", "trigger", "speech")]

    loaded = _load_models_together(loaders, concurrent=small.concurrent_loads)

    assert loaded == {name: threading.get_ident() for name, _ in loaders}
