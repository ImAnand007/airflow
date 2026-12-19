"""The `commands heard` score of the speech evaluation: the rules must read what was heard the
same way they read what was said.

No model, audio, GPU or microphone is touched: the router is given an empty app index (through the
real interface) and the speech backend is a fake, so only the comparison logic is exercised.
"""
from __future__ import annotations

import wave
from dataclasses import dataclass

import numpy as np

from runtime.fast import Router
from training.eval_stt import heard_same, reading, run


def router() -> Router:
    """A router that resolves no app from this Mac: site commands still go by rule."""
    return Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None)


def write_wav(path) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(np.zeros(16000, dtype=np.int16).tobytes())


@dataclass
class FakeUpdate:
    text: str


class FakeStream:
    def __init__(self, transcript: str):
        self.transcript = transcript

    def feed(self, chunk):
        return []

    def finish(self) -> FakeUpdate:
        return FakeUpdate(self.transcript)


class FakeBackend:
    name = "fake"

    def __init__(self, transcript: str):
        self.transcript = transcript

    def stream(self) -> FakeStream:
        return FakeStream(self.transcript)


# ------------------------------------------------------------------ the reading itself
def test_a_sentence_is_read_the_same_way_as_itself():
    assert heard_same(router(), "abrí Wikipedia", "abrí Wikipedia", "es")


def test_the_infinitive_is_heard_the_same_as_the_voseo_imperative():
    assert heard_same(router(), "andá a Wikipedia", "andar a Wikipedia", "es")
    assert heard_same(router(), "mostrame Wikipedia", "mostrar Wikipedia", "es")


def test_another_site_is_a_different_reading():
    assert not heard_same(router(), "abrí Wikipedia", "abrí YouTube", "es")


def test_a_search_query_that_came_out_wrong_is_a_different_reading():
    assert not heard_same(router(), "buscá vuelos a Bariloche", "buscá vuelos a Baliroche", "es")


def test_reading_names_the_intent_status_and_line():
    assert reading(router(), "abrí Wikipedia", "es") == [("open", "ready", 'open_url "https://www.wikipedia.org"')]


# ------------------------------------------------------------------ the score over a run
def test_a_run_counts_the_commands_the_rules_heard(tmp_path):
    write_wav(tmp_path / "c1.wav")
    commands = [{"id": "c1", "text": "abrí Wikipedia"}]

    result = run(FakeBackend("abrí Wikipedia"), commands, str(tmp_path), 1280, lang="es", router=router())

    assert result["commands_heard"] == 1
    assert result["heard_failed"] == []


def test_a_run_lists_the_commands_it_did_not_hear(tmp_path):
    write_wav(tmp_path / "c1.wav")
    commands = [{"id": "c1", "text": "abrí Wikipedia"}]

    result = run(FakeBackend("abrí YouTube"), commands, str(tmp_path), 1280, lang="es", router=router())

    assert result["commands_heard"] == 0
    assert [miss["id"] for miss in result["heard_failed"]] == ["c1"]
