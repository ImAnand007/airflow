from __future__ import annotations

from collections.abc import Callable

import numpy as np

from runtime.hush import StopListener
from runtime.phase import LongPhase
from runtime.stopflag import StopFlag
from transcription.base import CHUNK, Update

LOUD = np.full(CHUNK, 0.2, dtype=np.float32)
PRIVATE = np.full(CHUNK, 0.4, dtype=np.float32)
QUIET = np.zeros(CHUNK, dtype=np.float32)


class Capture:
    def __init__(self, on_finish: Callable[[], None] | None = None) -> None:
        self.chunks: list[np.ndarray] = []
        self.on_finish = on_finish

    def stream(self) -> Capture:
        return self

    def feed(self, chunk: np.ndarray) -> list[Update]:
        self.chunks.append(chunk)
        return []

    def finish(self) -> Update:
        if self.on_finish:
            self.on_finish()

        return Update(0.5, "stop")


def test_audio_outside_a_press_cannot_enter_the_next_stop_recording() -> None:
    capture, phase, stop = Capture(), LongPhase(), StopFlag()
    listener = StopListener(capture, phase, stop)
    with phase.held():
        for _ in range(4):
            listener.hear(PRIVATE, False)
        for _ in range(4):
            listener.hear(LOUD, True)
        listener.hear(PRIVATE, False)

    assert stop.is_set()
    assert len(capture.chunks) == 4
    assert all(chunk is LOUD for chunk in capture.chunks)


def test_a_closed_key_cannot_prime_a_stop_from_silence() -> None:
    capture, phase, stop = Capture(), LongPhase(), StopFlag()
    listener = StopListener(capture, phase, stop)
    with phase.held():
        for _ in range(4):
            listener.hear(PRIVATE, False)
        listener.hear(QUIET, True)
        listener.hear(QUIET, False)

    assert not capture.chunks
    assert not stop.is_set()


def test_a_cleared_interruption_invalidates_unfinished_speech() -> None:
    capture, phase, stop = Capture(), LongPhase(), StopFlag()
    listener = StopListener(capture, phase, stop)
    with phase.held():
        for _ in range(4):
            listener.hear(LOUD, True)
        stop.set()
        stop.clear()
        listener.hear(QUIET, False)
        assert not stop.is_set()

        for _ in range(4):
            listener.hear(LOUD, True)
        listener.hear(QUIET, False)

    assert stop.is_set()


def test_a_newer_interruption_during_decoding_discards_the_old_stop() -> None:
    phase, stop = LongPhase(), StopFlag()

    def cancel() -> None:
        stop.set()
        stop.clear()

    listener = StopListener(Capture(cancel), phase, stop)
    with phase.held():
        for _ in range(4):
            listener.hear(LOUD, True)
        listener.hear(QUIET, False)

    assert not stop.is_set()
    assert stop.revision() == 1


def test_a_delayed_stop_cannot_overwrite_a_newer_revision() -> None:
    stop = StopFlag()
    before = stop.revision()
    stop.set()
    stop.clear()

    assert not stop.set_if_current(before)
    assert not stop.is_set()
    assert stop.set_if_current(stop.revision())
    assert stop.is_set()
