from __future__ import annotations

import time

import pytest

from runtime.executor import DONE, Result
from runtime.fast import BRAIN, Router
from runtime.live import LiveCommand, _Run
from runtime.safety import StopFlag
from runtime.session import Report

SAFARI = 'open_app "Safari"'
BUNDLE = "com.apple.Safari"
INDEX = {"safari": "/Applications/Safari.app"}

SCROLL_DOWN = "scroll down"


class FakeReader:
    def __init__(self, bundle_id=BUNDLE):
        self.bundle_id = bundle_id
        self.keep_handles = False

    def front(self):
        return {"name": "Safari", "bundle_id": self.bundle_id, "path": "/Applications/Safari.app"}

    def pump(self, seconds):
        pass


class FakeExecutor:
    """Records every line it is asked for, with the snapshot it was judged on."""

    def __init__(self, statuses=None, risks=(), front=True):
        self.stop, self.dry_run = StopFlag(), False
        self.browser, self.last_opened = None, None
        self.statuses, self.risks, self.front = statuses or {}, set(risks), front
        self.ran, self.waited = [], []

    def run(self, action, snap, lang_code, wait=True):
        line = action.line()
        self.ran.append((line, snap))
        risk = "pay" if line in self.risks else None
        if line.startswith("open_app"):
            self.last_opened = "/Applications/Safari.app"
        return Result(self.statuses.get(line, DONE), line, risk=risk)

    def wait_front(self, path, timeout=4.0):
        self.waited.append(path)
        return self.front


class FakeSession:
    def __init__(self):
        self.reader, self.brain, self.calls = FakeReader(), object(), []

    def handle(self, transcript, lang_code, t0=None, history=None, first_snap=None, forbid=(), look=False, permit=None,
               max_rounds=None):
        self.calls.append((transcript, list(history or [])))
        return Report(lang=lang_code, transcript=transcript)


def router():
    return Router(apps_index=lambda: dict(INDEX), apps_resolve=lambda name, cutoff=0.72, prefix=True: None)


def command(**kw):
    ex = FakeExecutor(**{k: v for k, v in kw.items() if k in ("statuses", "risks", "front")})
    session = FakeSession()
    lc = LiveCommand(session, ex, router=router(), log=lambda *_: None, decide=lambda note: None)
    return lc, ex, session


@pytest.fixture
def commands():
    made = []

    def make(**kw):
        lc, ex, session = command(**kw)
        made.append(lc)
        return lc, ex, session

    yield make
    for lc in made:
        lc.close()


def run_again(lc, text="otra vez", code="es"):
    lc.start()
    return lc.finish(text, code)


def ran(ex):
    return [line for line, _ in ex.ran]


@pytest.mark.parametrize("code, text", [
    ("es", "otra vez"), ("es", "de nuevo"), ("es", "hacelo de nuevo"), ("es", "repetí"),
    ("es", "repetilo"), ("es", "che, otra vez"), ("en", "again"), ("en", "do it again"),
    ("en", "once more"), ("en", "one more time"), ("en", "hey, do that again"),
])
def test_a_repeat_is_recognised_in_both_languages(code, text):
    assert Router().is_repeat(text, code), text


@pytest.mark.parametrize("code, text", [
    ("es", "abrí Safari otra vez"), ("es", "repetí la búsqueda"), ("es", "buscá de nuevo"),
    ("es", "andá de nuevo a Wikipedia"), ("en", "play again"), ("en", "again and again"),
    ("en", "open the file"), ("en", "new note"),
])
def test_words_that_are_not_a_whole_request_to_repeat_the_last_one(code, text):
    assert not Router().is_repeat(text, code), text


def test_a_repeat_phrase_carries_no_rule_of_its_own():
    steps = [(s.intent, s.status) for s in Router().parse("otra vez", "es", final=True)]
    assert steps == [("none", BRAIN)]


def test_a_repeat_is_recognised_whatever_language_was_guessed():
    # The phrase carries no verb for language detection; a wrong guess must not lose it.
    assert Router().is_repeat("otra vez", "en")
    assert Router().is_repeat("again", "es")


def test_again_runs_the_last_request_lines_again_in_order(commands):
    lc, ex, _ = commands()
    lc.last_run = _Run((SCROLL_DOWN,), time.monotonic(), False, True, BUNDLE)

    run_again(lc)
    assert ran(ex) == [SCROLL_DOWN]


def test_a_repeated_line_is_judged_on_the_screen_read_now(commands):
    lc, ex, _ = commands()
    lc.last_run = _Run((SCROLL_DOWN,), time.monotonic(), False, True, BUNDLE)

    run_again(lc)
    _, snap = ex.ran[-1]
    assert snap is not None and snap.app.get("bundle_id") == BUNDLE


def test_a_repeated_line_is_read_again_after_one_that_changes_the_tree(commands):
    lc, ex, _ = commands()
    lc.last_run = _Run(("scroll down", "back"), time.monotonic(), False, True, BUNDLE)

    run_again(lc)
    assert ran(ex) == ["scroll down", "back"]
    first, second = ex.ran[0][1], ex.ran[1][1]
    assert first is not None and second is not None and first is not second


def test_again_works_in_english_too(commands):
    lc, ex, _ = commands()
    lc.last_run = _Run((SCROLL_DOWN,), time.monotonic(), False, True, BUNDLE)
    run_again(lc, "again", "en")
    assert ran(ex) == [SCROLL_DOWN]


def test_tab_and_key_are_repeatable_only_for_the_listed_words():
    """tab only with next or previous; key only for the volume and media combos."""
    from runtime.live import _is_repeatable
    assert _is_repeatable("tab next") and _is_repeatable("tab previous")
    assert not _is_repeatable("tab close") and not _is_repeatable("tab new")
    assert _is_repeatable("key playpause") and _is_repeatable("key volumeup")
    assert not _is_repeatable("key cmd+n") and not _is_repeatable('key "a"')
