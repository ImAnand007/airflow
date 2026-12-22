from __future__ import annotations

import pytest

from runtime.hush import is_stop_phrase
from tests.voice.test_stopphrases import LOUD, QUIET, listener


@pytest.mark.parametrize("said", [
    "Hey Airflow, stop", "Hey computer, stop it now", "Oye Airflow, pará", "Hola Airflow, basta.",
    "che compu, pará",
])
def test_a_stop_said_after_the_wake_phrase_ends_a_running_task(said: str) -> None:
    hush, _, phase, stop = listener(said)

    with phase.held():
        for chunk in [QUIET] + [LOUD] * 3 + [QUIET] * 6:
            hush.hear(chunk, None)

    assert stop.is_set()


@pytest.mark.parametrize("said", [
    "cancelá", "Cancela.", "cancelá eso", "pará eso", "detener", "stop that", "cancel that", "stop everything",
])
def test_the_usual_ways_to_call_a_task_off_are_stops(said: str) -> None:
    assert is_stop_phrase(said)


@pytest.mark.parametrize("said", [
    "Hey Airflow", "Hey Airflow, open the stop list", "Oye Airflow, para mañana", "cancelá la suscripción",
    "cancel that subscription", "stop that song",
])
def test_a_request_after_the_wake_phrase_is_not_a_stop(said: str) -> None:
    assert not is_stop_phrase(said)


@pytest.mark.parametrize("said", [
    "Airflow, stop", "Airflow, pará", "air flow stop it", "Air flow, basta.", "okay Airflow, stop now",
    "Airflow, por favor pará",
])
def test_a_stop_said_after_the_bare_name_ends_a_running_task(said: str) -> None:
    hush, _, phase, stop = listener(said)

    with phase.held():
        for chunk in [QUIET] + [LOUD] * 3 + [QUIET] * 6:
            hush.hear(chunk, None)

    assert stop.is_set()


@pytest.mark.parametrize("said", [
    "Airflow", "Airflow, open Notes", "Airflow, para mañana", "Airflow, stop the music", "stop Airflow",
    "open Airflow, stop", "free, stop", "airflowing, stop",
])
def test_the_bare_name_makes_no_other_sentence_a_stop(said: str) -> None:
    assert not is_stop_phrase(said)
