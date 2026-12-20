from __future__ import annotations

from runtime.realtime.bargein import BargeIn
from runtime.realtime.fake import FakeAudioOut, FakeBackend
from runtime.stopflag import StopFlag


def make() -> tuple[BargeIn, FakeBackend, FakeAudioOut, StopFlag]:
    backend, audio, stop, answered = FakeBackend(), FakeAudioOut(), StopFlag(), []
    bargein = BargeIn(backend, audio, stop, answered.append, "interrupted")

    return bargein, backend, audio, stop


def test_speech_started_stops_everything() -> None:
    bargein, backend, audio, stop = make()

    bargein.speech_started()

    assert backend.cancelled == 1
    assert audio.stopped == 1
    assert stop.is_set()


def test_a_stop_phrase_stops_everything() -> None:
    bargein, backend, audio, stop = make()

    bargein.heard("stop it")

    assert backend.cancelled == 1
    assert stop.is_set()


def test_other_speech_does_not_stop() -> None:
    bargein, backend, audio, stop = make()

    bargein.heard("open the notes")

    assert backend.cancelled == 0
    assert not stop.is_set()
