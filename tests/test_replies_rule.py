from datetime import datetime

import pytest

from runtime import lang, marks
from runtime.executor import DONE, Result
from runtime.fast import Router, Step
from runtime.live import LiveCommand
from runtime.safety import StopFlag
from runtime.session import Report

FIXED = datetime(2026, 12, 17, 13, 42)          # a Thursday


class FakeExecutor:
    def __init__(self):
        self.stop, self.dry_run, self.browser, self.last_opened = StopFlag(), False, None, None
        self.ran = []

    def run(self, action, snap, lang_code, wait=True):
        self.ran.append(action.line())
        return Result(DONE, action.line())

    def wait_front(self, path, timeout=4.0):
        return True


class FakeReader:
    def front(self):
        return {}

    def pump(self, seconds):
        pass


class FakeSession:
    def __init__(self):
        self.reader, self.brain, self.calls = FakeReader(), object(), []

    def handle(self, transcript, lang_code, t0=None, history=None, first_snap=None, forbid=(), look=False, permit=None,
               max_rounds=None):
        self.calls.append(transcript)
        return Report(lang=lang_code, transcript=transcript)


class FakeRouter:
    def __init__(self, steps=()):
        self.steps = list(steps)

    def parse(self, text, code, final=False, quiet_ms=0.0, site=None):
        return [Step(*step) for step in self.steps]

    def language(self, text, code):
        return code

    def is_task(self, steps, text, code):
        return False

    def task_like(self, text, code):
        return False

    def is_repeat(self, text, code):
        return False


def command(router=None):
    session = FakeSession()
    executor = FakeExecutor()
    live = LiveCommand(session, executor, router=router or FakeRouter(), log=lambda *_: None, decide=lambda note: None)
    return live, executor, session


@pytest.mark.parametrize("code, said", [
    (code, phrase)
    for code in ("es", "en")
    for entry in lang.load(code).fast["replies"]
    for phrase in entry["say"]
])
def test_every_reply_phrase_answers_with_a_note(code, said):
    assert marks.reply_line(said, code, FIXED) is not None


@pytest.mark.parametrize("code, said, note", [
    ("es", "¿me escuchás?", "Te escucho."),
    ("es", "che, ¿me escuchás?", "Te escucho."),
    ("es", "¿estás ahí?", "Te escucho."),
    ("es", "probando", "Te escucho."),
    ("es", "hola", "Te escucho."),
    ("es", "gracias", "De nada."),
    ("es", "muchas gracias", "De nada."),
    ("en", "are you there", "I'm listening."),
    ("en", "can you hear me", "I'm listening."),
    ("en", "hello", "I'm listening."),
    ("en", "thanks", "You're welcome."),
    ("en", "thank you", "You're welcome."),
])
def test_a_short_reply_is_its_packs_note(code, said, note):
    assert marks.reply_line(said, code, FIXED) == f'note "{note}"'


@pytest.mark.parametrize("code, said, line", [
    ("es", "¿qué hora es?", 'note "Son las 13:42."'),
    ("en", "what time is it", 'note "It\'s 13:42."'),
    ("es", "¿qué día es hoy?", 'note "Hoy es jueves 17 de diciembre."'),
    ("en", "what day is today", 'note "Today is Thursday December 17."'),
])
def test_the_clock_placeholders_are_filled_in_the_packs_language(code, said, line):
    assert marks.reply_line(said, code, FIXED) == line


@pytest.mark.parametrize("code, said", [
    ("es", "hola, abrí Safari"),
    ("es", "¿me escuchás? abrí Safari"),
    ("en", "thanks, open Safari"),
])
def test_a_reply_phrase_inside_a_longer_request_is_not_a_reply(code, said):
    assert marks.reply_line(said, code, FIXED) is None


@pytest.mark.parametrize("code, said", [
    ("es", "borrá los dibujos"),
    ("es", "limpiá la pantalla"),
    ("en", "clear the drawings"),
    ("en", "clear the screen marks"),
])
def test_erase_words_ask_for_every_mark_to_go_away(code, said):
    assert marks.reply_line(said, code, FIXED) == "erase"


def test_a_partial_transcript_does_not_get_a_reply():
    router = Router(apps_index=lambda: {}, apps_resolve=lambda name, cutoff=0.72, prefix=True: None)
    live, executor, _ = command(router)

    live.update("¿me escuchás?", "es")

    assert executor.ran == []
    live.close()


def test_the_final_transcript_shows_the_reply_without_a_model():
    live, executor, session = command()

    report = live.finish("¿me escuchás?", "es")

    assert executor.ran == ['note "Te escucho."']
    assert session.calls == []
    assert report.finished and report.used_brain is False
    live.close()


def test_the_time_is_answered_without_a_model():
    live, executor, session = command()

    report = live.finish("¿qué hora es?", "es")

    assert len(executor.ran) == 1 and executor.ran[0].startswith('note "Son las ')
    assert session.calls == [] and report.finished
    live.close()


def test_erase_is_carried_out_without_a_model():
    live, executor, _ = command()

    report = live.finish("borrá los dibujos", "es")

    assert executor.ran == ["erase"]
    assert report.finished
    live.close()


def test_hola_abri_safari_still_opens_safari():
    router = Router(apps_index=lambda: {"safari": "/Applications/Safari.app"},
                    apps_resolve=lambda name, cutoff=0.72, prefix=True: None)
    live, executor, _ = command(router)

    report = live.finish("hola, abrí Safari", "es")

    assert 'open_app "Safari"' in executor.ran
    assert report.finished
    live.close()


@pytest.mark.parametrize("language, greeting", [
    ("es", "Hola, ¿cómo estás?"), ("es", "hola como estas"), ("en", "Hi, how are you?"),
])
def test_greetings_are_answered_without_an_account(language: str, greeting: str) -> None:
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *arguments: None)
    live, executor, session = command(router)
    try:
        live.update(greeting, language, quiet_ms=500)
        live.update(greeting, language, quiet_ms=500)
        report = live.finish(greeting, language)
    finally:
        live.close()

    assert not report.error and not report.used_brain and not session.calls
    assert len(executor.ran) == 1 and executor.ran[0].startswith('note "')


def test_a_spoken_video_search_waits_for_the_title_and_does_not_play_the_first_result() -> None:
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *arguments: None)
    live, executor, session = command(router)
    try:
        live.update("buscá un video de", "es", quiet_ms=500)
        live.update("buscá un video de GTA", "es", quiet_ms=500)
        report = live.finish("buscá un video de GTA seis", "es")
    finally:
        live.close()

    assert report.finished and not session.calls and not report.misfires
    assert executor.ran == ['open_url "https://www.youtube.com/results?search_query=GTA+seis"']
