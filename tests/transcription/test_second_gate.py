from runtime.fast import READY
from runtime.live import listen
from tests.support.live_audio import Key, NOTES, OPEN, Script, Speech, WakeWord
from tests.support.live_fakes import make


class RecordingSecond:
    def __init__(self, corrected=None):
        self.corrected, self.calls = corrected, []

    def better(self, chunks, text, lang):
        self.calls.append((len(chunks), text, lang))
        return self.corrected


def listen_once(final, activation, second, table=OPEN, events=("start", None, "end"), chunks=3, partials=()):
    lc, ex, _ = make(table)
    lc.speech_started = lambda: None
    source = [b"x"] * chunks
    reports = list(listen(source, Speech(partials, final), lc, "es", activation=activation, second=second,
                          endpointer_factory=lambda: Script(events)))
    return reports, ex


def test_a_hold_shortcut_never_asks_for_a_second_hearing():
    second = RecordingSecond(("abrí notas", "es"))
    key = Key([True, True, False])
    key.cancelled = True

    reports, ex = listen_once("avris afari", key, second, events=("start", None, None))

    assert reports == [] and ex.ran == [] and second.calls == []


def test_a_sentence_without_the_wake_phrase_never_asks_for_a_second_hearing():
    second = RecordingSecond(("Che abrí notas", "es"))

    reports, ex = listen_once("avris afari", WakeWord(), second)

    assert reports == [] and ex.ran == [] and second.calls == []


def test_a_wake_phrase_without_a_command_never_asks_for_a_second_hearing():
    second = RecordingSecond(("Che abrí notas", "es"))

    reports, ex = listen_once("che", WakeWord(), second)

    assert reports == [] and ex.ran == [] and second.calls == []


def test_an_accepted_command_that_was_not_understood_is_heard_again_in_another_language():
    second = RecordingSecond(("open notes", "en"))
    table = {"open notes": [(0, "open", READY, NOTES, "open notes")]}

    reports, ex = listen_once("avris afari", None, second, table=table)

    assert [r.transcript for r in reports] == ["open notes"] and reports[0].lang == "en"
    assert ex.ran == [NOTES] and len(second.calls) == 1
    assert second.calls[0][0] > 0 and second.calls[0][1:] == ("avris afari", "es")


def test_a_wake_command_that_was_not_understood_is_heard_again_after_acceptance():
    second = RecordingSecond(("Che abrí notas", "es"))

    reports, ex = listen_once("che avris afari", WakeWord(), second)

    assert [r.transcript for r in reports] == ["abrí notas"] and ex.ran == [NOTES]
    assert len(second.calls) == 1 and second.calls[0][1:] == ("che avris afari", "es")


def test_a_held_command_that_was_not_understood_is_heard_again():
    second = RecordingSecond(("abrí notas", "es"))
    key = Key([True, True, False])

    reports, ex = listen_once("avris afari", key, second, events=("start", None, None))

    assert [r.transcript for r in reports] == ["abrí notas"] and ex.ran == [NOTES]
    assert len(second.calls) == 1 and second.calls[0][1:] == ("avris afari", "es")


def test_a_negative_command_cannot_become_an_affirmative_on_replay() -> None:
    second = RecordingSecond(("abrí notas", "es"))

    reports, executor = listen_once("no abrí notas", None, second)

    assert [report.transcript for report in reports] == ["no abrí notas"]
    assert executor.ran == [] and second.calls == []


def test_negation_is_checked_after_the_wake_phrase() -> None:
    second = RecordingSecond(("che abrí notas", "es"))

    reports, executor = listen_once("che no abrí notas", WakeWord(), second)

    assert [report.transcript for report in reports] == ["no abrí notas"]
    assert executor.ran == [] and second.calls == []
