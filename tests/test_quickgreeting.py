from datetime import datetime
from pathlib import Path

import pytest
import yaml

from runtime import marks
from runtime.executor import DONE, Result
from runtime.fast import Router
from runtime.live import LiveCommand
from runtime.safety import StopFlag
from runtime.session import Report

FIXED = datetime(2026, 12, 19, 9, 30)
SPANISH_GREETING = 'note "¡Hola! Todo bien, gracias. Te escucho."'
SPANISH_PRESENCE = 'note "Te escucho."'
ENGLISH_GREETING = 'note "I\'m here and ready to help."'
ENGLISH_PRESENCE = 'note "I\'m listening."'


class FakeExecutor:
    def __init__(self) -> None:
        self.stop, self.dry_run, self.browser, self.last_opened = StopFlag(), False, None, None
        self.ran: list[str] = []

    def run(self, action, snap, lang_code, wait=True):
        self.ran.append(action.line())
        return Result(DONE, action.line())

    def wait_front(self, path: str, timeout: float = 4.0) -> bool:
        return True


class FakeReader:
    def front(self) -> dict:
        return {}

    def pump(self, seconds: float) -> None:
        pass


class FakeSession:
    def __init__(self) -> None:
        self.reader, self.brain, self.calls = FakeReader(), object(), []

    def handle(self, transcript, lang_code, t0=None, history=None, first_snap=None, forbid=(), look=False,
               permit=None, max_rounds=None):
        self.calls.append(transcript)
        return Report(lang=lang_code, transcript=transcript)


def command(router: Router | None = None) -> tuple[LiveCommand, FakeExecutor, FakeSession]:
    session, executor = FakeSession(), FakeExecutor()
    rules = router or Router(apps_index=lambda: {}, apps_resolve=lambda *arguments: None)
    rules.browser_path = lambda: None
    live = LiveCommand(session, executor, router=rules, log=lambda *_: None, decide=lambda note: None)
    return live, executor, session


def quick_greetings() -> list[tuple[str, str]]:
    path = Path(__file__).resolve().parents[1] / "data" / "eval" / "challenges" / "quick.yaml"
    entries = yaml.safe_load(path.read_text(encoding="utf-8"))
    greetings = []
    for entry in entries.values():
        if entry.get("kind") != "greeting":
            continue
        for language in ("es", "en"):
            greetings.append((language, str(entry[language][0])))
    return greetings


@pytest.mark.parametrize("code, said", quick_greetings())
def test_every_quick_greeting_is_answered_with_a_note(code: str, said: str) -> None:
    line = marks.reply_line(said, code, FIXED)

    assert line is not None and line.startswith('note "')


@pytest.mark.parametrize("code, said, expected", [
    ("es", "Buen día, ¿cómo te encontrás?", SPANISH_GREETING),
    ("es", "Oye, ¿seguís por ahí?", SPANISH_PRESENCE),
    ("es", "Hola a todos, ¿cómo están?", SPANISH_GREETING),
    ("es", "Mucho gusto, ¿cómo va la vida?", SPANISH_GREETING),
    ("es", "Muy buenas, un gusto saludar", SPANISH_GREETING),
    ("es", "¿Cómo se siente usted?", SPANISH_GREETING),
    ("en", "Hey there, how's it going today?", ENGLISH_GREETING),
    ("en", "Good evening, everyone", ENGLISH_GREETING),
    ("en", "Pardon me, are you listening?", ENGLISH_PRESENCE),
    ("en", "Nice to meet you, how are you?", ENGLISH_GREETING),
    ("en", "How have you been?", ENGLISH_GREETING),
    ("en", "What's new?", ENGLISH_GREETING),
])
def test_a_new_greeting_variant_is_answered_in_its_language(code: str, said: str, expected: str) -> None:
    assert marks.reply_line(said, code, FIXED) == expected


@pytest.mark.parametrize("code, said", [
    ("es", "Buenos días, abrí la calculadora"),
    ("es", "Hola, buscá gatos en Google"),
    ("es", "¿Cómo estás? decime la hora"),
    ("es", "Buenas tardes, borrá los dibujos"),
    ("es", "¿Qué hacés? abrí Notes"),
    ("es", "Hola, ¿cómo estás? abrí Safari"),
    ("es", "Buenos días, ¿me escuchás? abrí Safari"),
    ("es", "Buenas tardes, ¿cómo estás? borrá las marcas"),
    ("es", "¿Estás?"),
    ("en", "Good morning, open Safari"),
    ("en", "How are you doing? search for cats"),
    ("en", "Hello, delete the file"),
    ("en", "Hello, how are you? open Notes"),
    ("en", "Are you there yet?"),
    ("en", "Are you there now? open Safari"),
    ("en", "What's up with the weather?"),
    ("en", "What's new in Paris?"),
    ("en", "Good morning, who are you?"),
    ("en", "Nice to meet you, send the email"),
    ("en", "Good evening, clear the screen"),
])
def test_greeting_words_inside_an_action_are_not_a_reply(code: str, said: str) -> None:
    assert marks.reply_line(said, code, FIXED) is None


def test_greeting_phrase_parsing_is_reused_for_the_same_language_pack() -> None:
    first = marks._reply_pack("es")
    second = marks._reply_pack("es")

    assert first is second


def test_user_text_is_never_kept_in_the_language_pack_cache() -> None:
    marks._reply_pack("es")
    marks._reply_pack("en")
    before = marks._reply_pack.cache_info()

    marks.reply_line("Buen día, ¿cómo te encontrás?", "es", FIXED)
    marks.reply_line("Hola, ¿cómo estás?", "es", FIXED)
    marks.reply_line("¿Qué hacés? abrí Notes", "es", FIXED)
    marks.reply_line("Hola, abrí Safari", "xx", FIXED)
    after = marks._reply_pack.cache_info()

    assert after.currsize == before.currsize
    assert after.misses == before.misses


@pytest.mark.parametrize("language, greeting", [
    ("es", "Buen día, ¿cómo te encontrás?"),
    ("en", "Good evening, everyone"),
])
def test_a_composed_greeting_is_answered_without_a_model(language: str, greeting: str) -> None:
    live, executor, session = command()
    try:
        live.update(greeting, language, quiet_ms=500)
        report = live.finish(greeting, language)
    finally:
        live.close()

    assert not report.error and not report.used_brain and not session.calls
    assert len(executor.ran) == 1 and executor.ran[0].startswith('note "')


def test_an_action_after_a_greeting_still_reaches_the_router() -> None:
    router = Router(apps_index=lambda: {"safari": "/Applications/Safari.app"},
                    apps_resolve=lambda *arguments: None)
    live, executor, _ = command(router)
    try:
        live.finish("Buenos días, abrí Safari", "es")
    finally:
        live.close()

    assert executor.ran == ['open_app "Safari"']
