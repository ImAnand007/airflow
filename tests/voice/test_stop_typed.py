from __future__ import annotations

import pytest

from runtime.listening import listen
from tests.support.live_audio import Key, Script, Speech, WakeWord
from tests.voice.test_voice_ownership import FakeLive

CHUNKS = [b"a", b"b", b"c"]


def is_stopped_by(said: str, activation: object, is_typed_running: bool = True,
                  partials: tuple[str, ...] = ("che",)) -> bool:
    """Whether saying this stops a typed command that holds the live session."""
    live = FakeLive()
    if is_typed_running:
        assert live.command_owner.try_acquire(object())

    reports = list(listen(CHUNKS, Speech(partials, said), live, "es", once=True, activation=activation,
                          endpointer_factory=lambda: Script(["start", None, "end"])))

    assert not (is_typed_running and reports)
    return live.ex.stop.is_set()


@pytest.mark.parametrize("said, activation", [
    ("pará", Key([True, True, False])), ("che, pará", WakeWord()), ("stop", None),
])
def test_a_stop_phrase_stops_a_typed_command(said: str, activation: object) -> None:
    assert is_stopped_by(said, activation)


def test_a_wake_phrase_heard_only_at_the_end_still_stops_a_typed_command() -> None:
    assert is_stopped_by("che, pará", WakeWord(), partials=())


@pytest.mark.parametrize("said, activation", [
    ("Freefall, pará", WakeWord()), ("free fall stop", WakeWord()), ("Freefall, stop", Key([True, True, False])),
])
def test_a_stop_after_the_bare_name_stops_a_typed_command(said: str, activation: object) -> None:
    assert is_stopped_by(said, activation)


@pytest.mark.parametrize("said", ["stop", "Freefall", "Freefall, abrí notas", "ahora pará la música"])
def test_what_was_not_said_to_the_agent_leaves_a_typed_command_running(said: str) -> None:
    assert not is_stopped_by(said, WakeWord())


def test_a_stop_after_the_bare_name_does_not_open_a_command() -> None:
    live = FakeLive()

    reports = list(listen(CHUNKS, Speech(("Freefall, pará",), "Freefall, pará"), live, "es", once=True,
                          activation=WakeWord(), endpointer_factory=lambda: Script(["start", None, "end"])))

    assert not reports and not live.ex.stop.is_set()


def test_another_sentence_leaves_a_typed_command_running() -> None:
    assert not is_stopped_by("abrí el documento para mañana", Key([True, True, False]))


def test_a_shortcut_with_the_key_to_talk_does_not_stop_a_typed_command() -> None:
    key = Key([True, True, False])
    key.cancelled = True

    assert not is_stopped_by("pará", key)


def test_a_stop_phrase_with_no_other_command_is_an_ordinary_request() -> None:
    assert not is_stopped_by("pará", None, is_typed_running=False)
