import threading

import numpy as np
import pytest

from runtime.hush import StopListener, is_stop_phrase
from runtime.phase import LongPhase
from runtime.safety import StopFlag
from transcription.base import Update

QUIET, LOUD = np.zeros(1280, dtype=np.float32), np.full(1280, 0.2, dtype=np.float32)
SAID = [QUIET] * 2 + [LOUD] * 4 + [QUIET] * 6


class Said:
    """A backend whose every stream decodes to the same words."""

    def __init__(self, text: str):
        self.text, self.streams, self.fed = text, 0, 0

    def stream(self):
        self.streams += 1
        return self

    def feed(self, chunk):
        self.fed += 1
        return [Update(time=1.0, text=self.text, lang="es")]

    def finish(self):
        return Update(time=1.0, text=self.text, lang="es")


def listener(text: str):
    backend, phase, stop = Said(text), LongPhase(), StopFlag()
    return StopListener(backend, phase, stop), backend, phase, stop


@pytest.mark.parametrize("said", ["pará", "Pará.", "che, pará", "basta", "ya está", "listo, pará", "stop",
                                  "that's enough", "okay, stop it"])
def test_a_short_decode_with_a_stop_phrase_is_a_stop(said):
    assert is_stop_phrase(said)


@pytest.mark.parametrize("said", ["Hey Freefall, stop", "Hola Freefall, pará.", "che freefall, basta",
                                  "Hey, free fall, that's enough", "hey computer, stop"])
def test_a_stop_said_after_the_greeting_is_a_stop(said):
    assert is_stop_phrase(said)


@pytest.mark.parametrize("said", ["Hey Freefall", "Hey Freefall, open Notes", "hola freefall, abrí la parada"])
def test_the_greeting_alone_or_before_another_request_is_not_a_stop(said):
    assert not is_stop_phrase(said)


@pytest.mark.parametrize("said", ["abrí el documento para mañana a la tarde", "comprá pan para el desayuno de hoy",
                                  "parada", "this is not enough to stop the music now please", ""])
def test_a_long_sentence_or_a_longer_word_is_not_a_stop(said):
    assert not is_stop_phrase(said)


def test_a_stop_phrase_said_in_a_long_phase_sets_the_stop_flag():
    hush, backend, phase, stop = listener("pará")

    with phase.held():
        taken = [hush.hear(chunk, None) for chunk in SAID]

    assert all(taken) and stop.is_set() and backend.streams == 1


def test_para_inside_a_long_sentence_does_not_stop():
    hush, _, phase, stop = listener("abrí el documento para mañana a la tarde")

    with phase.held():
        for chunk in SAID:
            hush.hear(chunk, None)

    assert not stop.is_set()


def test_outside_a_long_phase_nothing_is_decoded_and_the_audio_is_left_alone():
    hush, backend, _, stop = listener("pará")

    taken = [hush.hear(chunk, None) for chunk in SAID]

    assert taken == [False] * len(SAID) and backend.streams == 0 and backend.fed == 0 and not stop.is_set()


def test_a_stop_begun_in_a_long_phase_that_ends_is_never_decoded():
    hush, backend, phase, stop = listener("pará")

    with phase.held():
        for chunk in SAID[:5]:
            hush.hear(chunk, None)
    fed = backend.fed
    for chunk in SAID[5:]:
        hush.hear(chunk, None)

    assert backend.fed == fed and not stop.is_set()


def test_in_hold_mode_what_is_said_with_the_key_up_is_not_heard():
    hush, backend, phase, stop = listener("pará")

    with phase.held():
        for chunk in SAID:
            hush.hear(chunk, False)

    assert backend.streams == 0 and not stop.is_set()


def test_in_hold_mode_a_stop_said_with_the_key_down_ends_when_the_key_is_let_go():
    hush, _, phase, stop = listener("pará")

    with phase.held():
        for chunk in [QUIET] + [LOUD] * 4 + [QUIET] * 6:
            hush.hear(chunk, True)
        assert not stop.is_set()                  # a pause with the key down does not end it
        hush.hear(QUIET, False)

    assert stop.is_set()


def test_a_long_phase_cannot_end_while_a_stop_is_being_decoded():
    phase, entered, leave, left = LongPhase(), threading.Event(), threading.Event(), threading.Event()

    def long_work():
        with phase.held():
            entered.set()
            leave.wait(2)
        left.set()

    thread = threading.Thread(target=long_work)
    thread.start()
    entered.wait(2)
    with phase.hearing() as is_long:
        leave.set()
        has_left_while_decoding = left.wait(0.1)
    thread.join(2)

    assert is_long and not has_left_while_decoding and left.is_set()


def test_outside_a_long_phase_hearing_says_so():
    with LongPhase().hearing() as is_long:
        assert not is_long


@pytest.mark.parametrize("said", ["para mañana", "comprá pan para el desayuno", "para el desayuno",
                                  "un edificio alto"])
def test_a_short_sentence_that_only_contains_a_stop_word_is_not_a_stop(said):
    assert not is_stop_phrase(said)


@pytest.mark.parametrize("said", ["che, pará", "pará, dale", "please stop", "hey stop it"])
def test_a_stop_phrase_with_a_filler_still_stops(said):
    assert is_stop_phrase(said)


def test_the_preposition_in_a_short_sentence_does_not_interrupt_a_long_phase():
    hush, _, phase, stop = listener("comprá pan para el desayuno")

    with phase.held():
        for chunk in SAID:
            hush.hear(chunk, None)

    assert not stop.is_set()


def test_a_partial_stop_can_be_corrected_to_a_preposition_before_release() -> None:
    hush, backend, phase, stop = listener("para")

    with phase.held():
        for chunk in SAID:
            hush.hear(chunk, True)
        assert backend.fed and not stop.is_set()

        backend.text = "para mañana"
        hush.hear(QUIET, False)

    assert not stop.is_set()


def test_a_stop_already_set_is_not_decoded_again_in_a_long_phase():
    hush, backend, phase, stop = listener("pará")
    stop.set()

    with phase.held():
        taken = [hush.hear(chunk, None) for chunk in SAID]

    assert all(taken) and backend.streams == 0


def test_a_filler_from_another_language_cannot_preempt_a_complete_stop() -> None:
    assert is_stop_phrase("Afbryd nu")
    assert is_stop_phrase("Hey, afbryd nu, tak")
    assert not is_stop_phrase("Afbryd nu samtalen med dem")


@pytest.mark.parametrize("said", [
    "stop stop stop", "Stopp, hör auf!", "Basta, fermati", "Állj, hagyd abba",
    "Стоп, отмена", "Tak dost, přestaň", "Please stop, stop it now, please",
])
def test_successive_short_stop_commands_end_a_task(said: str) -> None:
    assert is_stop_phrase(said)


@pytest.mark.parametrize("said", [
    "Don't stop stop", "stop and cancel", "stop stop the music", "stop please play",
    "stop stop stop stop stop stop stop", "cancel subscription", "para parar el auto",
])
def test_stop_repetition_still_requires_the_entire_utterance(said: str) -> None:
    assert not is_stop_phrase(said)


@pytest.mark.parametrize("command", [
    "Kuule lõpeta kohe", "Stok, sustabdyk dabar", "Apstājies tūlīt", "Ieqaf minn hekk",
    "Hej stój", "Stai, oprește-te acum", "Prestaň už", "Prekini takoj", "Стій, зупинись",
])
def test_interruptions_stop_a_running_task_only_as_a_standalone_request(command: str) -> None:
    hush, _, phase, stop = listener(command)
    with phase.held():
        for chunk in SAID:
            hush.hear(chunk, None)

    assert stop.is_set()
    assert not is_stop_phrase(f"Atlas {command}")
