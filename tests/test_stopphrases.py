import numpy as np

from runtime.hush import StopListener
from runtime.phase import LongPhase
from runtime.safety import StopFlag
from transcription.base import Update

QUIET, LOUD = np.zeros(1280, dtype=np.float32), np.full(1280, 0.2, dtype=np.float32)


class Said:
    def __init__(self, text: str) -> None:
        self.text, self.streams, self.fed = text, 0, 0

    def stream(self):
        self.streams += 1
        return self

    def feed(self, chunk):
        self.fed += 1
        return [Update(time=1.0, text=self.text, lang="es")]

    def finish(self):
        return Update(time=1.0, text=self.text, lang="es")


def listener(text: str) -> tuple[StopListener, Said, LongPhase, StopFlag]:
    backend, phase, stop = Said(text), LongPhase(), StopFlag()
    return StopListener(backend, phase, stop), backend, phase, stop


def test_a_stop_said_in_a_long_phase_over_noise_still_stops() -> None:
    hush, backend, phase, stop = listener("pará")
    with phase.held():
        for chunk in [QUIET] + [LOUD] * 3 + [QUIET] * 6:
            hush.hear(chunk, None)

    assert stop.is_set() and backend.streams == 1


def test_a_long_phase_that_ends_before_the_next_one_does_not_miss_the_stop() -> None:
    hush, backend, phase, stop = listener("pará")
    with phase.held():
        for _ in range(3):
            hush.hear(LOUD, None)          # speech is left open when the phase ends
    hush.hear(QUIET, None)                 # the phase ended: this audio is heard after the command

    with phase.held():
        for chunk in [QUIET] * 2 + [LOUD] * 4 + [QUIET] * 6:
            hush.hear(chunk, None)

    assert stop.is_set() and backend.streams == 2


def test_consecutive_long_phases_discard_an_unfinished_utterance_without_an_intervening_chunk() -> None:
    hush, backend, phase, stop = listener("pará")
    with phase.held():
        for _ in range(55):
            hush.hear(LOUD, None)

    with phase.held():
        for chunk in [LOUD] * 4 + [QUIET] * 6:
            hush.hear(chunk, None)

    assert stop.is_set() and backend.streams == 2


def test_nested_long_phases_do_not_discard_an_utterance() -> None:
    hush, backend, phase, stop = listener("pará")
    with phase.held():
        for _ in range(3):
            hush.hear(LOUD, None)

        with phase.held():
            for chunk in [LOUD] * 3 + [QUIET] * 6:
                hush.hear(chunk, None)

    assert stop.is_set() and backend.streams == 1


def test_a_sentence_that_only_contains_a_stop_word_does_not_stop_a_long_phase() -> None:
    hush, _, phase, stop = listener("abrí el documento para mañana a la tarde")
    with phase.held():
        for chunk in [QUIET] * 2 + [LOUD] * 4 + [QUIET] * 6:
            hush.hear(chunk, None)

    assert not stop.is_set()


def test_once_a_stop_is_set_no_further_audio_is_decoded() -> None:
    hush, backend, phase, stop = listener("pará")
    stop.set()

    with phase.held():
        heard = [hush.hear(chunk, None) for chunk in [QUIET] + [LOUD] * 4 + [QUIET] * 6]

    assert all(heard) and backend.streams == 0
