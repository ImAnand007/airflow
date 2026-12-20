from __future__ import annotations

import types

import pytest

from runtime import lang
from runtime import target as command_target
from runtime.actions import ParseError, TREE_CHANGING, parse_line
from runtime.executor import DONE, FAILED, Executor, Result
from runtime.fast import BRAIN, READY, Router, Step
from runtime.live import LiveCommand
from runtime.safety import AllowAll, StopFlag
from runtime.session import Report
from runtime.windows import place

SAFARI = 'open_app "Safari"'
SINGLE = (0.0, 25.0, 1440.0, 875.0)
LEFT_SCREEN = (-1920.0, 25.0, 1920.0, 1055.0)


@pytest.fixture(autouse=True)
def background_off(monkeypatch):
    """These cases are about window placement: they run as if background work is turned off."""
    monkeypatch.setattr(command_target, "is_enabled", lambda: False)


def router():
    """A router that never looks for an installed app on this Mac."""
    return Router(apps_index=lambda: {}, apps_resolve=lambda name, cutoff=0.72, prefix=True: None)


def clauses(text, code, **parse_kw):
    return [(s.intent, s.status, s.line) for s in router().parse(text, code, **parse_kw)]


@pytest.mark.parametrize("code, text, line", [
    ("es", "poné la ventana a la izquierda", "window left"),
    ("es", "maximizá la ventana", "window full"),
    ("en", "put the window on the right", "window right"),
    ("en", "center the window", "window center"),
])
def test_a_window_request_is_ready_in_both_languages(code, text, line):
    assert clauses(text, code, final=True) == [("window", READY, line)]


@pytest.mark.parametrize("code, text", [
    ("es", "abrime la ventana nueva"), ("es", "cerrá esta ventana"), ("es", "andá a la ventana"),
    ("en", "open the window"), ("en", "close this window"), ("en", "show me the window"),
])
def test_words_about_a_window_that_ask_for_nothing_of_the_sort(code, text):
    assert all(status != READY for _, status, _ in clauses(text, code, final=True)), text


def test_the_beginning_of_a_window_phrase_waits_for_a_close():
    assert clauses("ventana", "es") == [("window", "wait", None)]
    assert clauses("ventana", "es", final=True) == [("window", BRAIN, None)]      # only the start of a phrase
    assert clauses("move the window", "en") == [("window", "wait", None)]
    assert clauses("move the window to the left", "en") == [("window", READY, "window left")]


def test_every_window_phrase_has_one_side():
    for code in ("es", "en"):
        sides = (lang.load(code).fast.get("window_words") or {})
        assert sides
        for side, phrases in sides.items():
            for phrase in phrases:
                assert clauses(phrase, code, final=True) == [("window", READY, f"window {side}")], phrase


@pytest.mark.parametrize("word", ["left", "right", "full", "center"])
def test_the_window_line_round_trips(word):
    action = parse_line(f"window {word}")
    assert (action.verb, action.text, action.target) == ("window", word, None)
    assert action.line() == f"window {word}" and parse_line(action.line()) == action
    assert "window" in TREE_CHANGING          # moving it changes the tree, so the ids are read again


@pytest.mark.parametrize("bad", ["window", "window sideways", "window #2", 'window "left"',
                                 "window left extra", "window up"])
def test_a_malformed_window_line_is_rejected(bad):
    with pytest.raises(ParseError):
        parse_line(bad)


@pytest.mark.parametrize("word, frame, keeps_size", [
    ("left", [0.0, 25.0, 720.0, 875.0], False),
    ("right", [720.0, 25.0, 720.0, 875.0], False),
    ("full", [0.0, 25.0, 1440.0, 875.0], False),
    ("center", [270.0, 162.5, 900.0, 600.0], True),
])
def test_each_word_places_the_window_and_says_whether_it_resizes(word, frame, keeps_size):
    placed = place(word, SINGLE, (900.0, 600.0))
    assert placed.as_frame() == frame
    assert placed.keeps_size is keeps_size


def test_a_second_screen_to_the_left_keeps_its_negative_x():
    assert place("left", LEFT_SCREEN, (800.0, 600.0)).as_frame() == [-1920.0, 25.0, 960.0, 1055.0]
    assert place("right", LEFT_SCREEN, (800.0, 600.0)).as_frame() == [-960.0, 25.0, 960.0, 1055.0]
    assert place("center", LEFT_SCREEN, (800.0, 600.0)).as_frame() == [-1360.0, 252.5, 800.0, 600.0]


class FakeWindows:
    def __init__(self, current=(0.0, 0.0, 900.0, 600.0), visible=SINGLE, clamps_to=None, accepts=True, window=True):
        self.current, self.visible, self.clamps_to = list(current), visible, clamps_to
        self.accepts, self.has_window, self.moves = accepts, window, []

    def front_window(self):
        return "win" if self.has_window else None

    def frame(self, window):
        return tuple(self.current) if self.current is not None else None

    def visible_frame(self, window):
        return self.visible

    def move(self, window, placement, original):
        self.moves.append(placement)
        if not self.accepts:
            return False
        if self.clamps_to is not None and len(self.moves) == 1:
            self.current = list(self.clamps_to)      # the first move ends elsewhere; a later one is taken
        else:
            self.current = placement.as_frame()
        return True


def window(fake, line):
    return Executor(types.SimpleNamespace(), AllowAll(), windows=fake).run(parse_line(line), None, "es")


@pytest.mark.parametrize("line, wanted", [
    ("window left", [0.0, 25.0, 720.0, 875.0]),
    ("window right", [720.0, 25.0, 720.0, 875.0]),
    ("window full", [0.0, 25.0, 1440.0, 875.0]),
    ("window center", [270.0, 162.5, 900.0, 600.0]),
])
def test_the_executor_places_the_window_and_checks_it_arrived(line, wanted):
    fake = FakeWindows()
    result = window(fake, line)
    assert result.status == DONE and fake.moves[0].as_frame() == wanted and fake.current == wanted


@pytest.mark.parametrize("built", [
    {"clamps_to": (0.0, 25.0, 700.0, 875.0)},   # it ends somewhere else
    {"accepts": False},                         # the Mac refuses the move
    {"window": False},                          # there is nothing in front
])
def test_a_window_that_did_not_arrive_the_way_it_was_put_fails_with_a_reason(built):
    result = window(FakeWindows(**built), "window full")
    assert result.status == FAILED and result.detail


def test_a_window_that_ends_clamped_is_put_back_and_fails():
    """Point 9: when the system accepts the writes but the window ends somewhere
    else (clamped), the original frame is restored and the action fails."""
    fake = FakeWindows(clamps_to=(0.0, 25.0, 700.0, 875.0))   # system clamped the size
    result = window(fake, "window full")

    assert result.status == FAILED and "put back" in result.detail
    # the original frame is put back: a second move to the starting frame
    assert len(fake.moves) == 2
    assert fake.moves[1].as_frame() == [0.0, 0.0, 900.0, 600.0]


class ClampedWindows(FakeWindows):
    """The system accepts the writes, ends the window somewhere else, and does not put it back."""

    def move(self, window, placement, original):
        self.moves.append(placement)
        self.current = [0.0, 25.0, 700.0, 875.0]
        return True


def test_a_clamped_window_that_was_not_put_back_says_where_it_was_left():
    result = window(ClampedWindows(), "window full")

    assert result.status == FAILED
    assert "put back" not in result.detail            # it is not back: the reason does not say it is
    assert "700" in result.detail                     # ... and it says where the window was left


class FakeReader:
    def front(self):
        return {"name": "Safari", "bundle_id": "com.apple.Safari", "path": "/Applications/Safari.app"}

    def pump(self, seconds):
        pass


class FakeExecutor:
    def __init__(self, front=True, failed=()):
        self.stop, self.dry_run = StopFlag(), False
        self.browser, self.last_opened, self.front = None, None, front
        self.failed = set(failed)
        self.ran, self.waited = [], []

    def run(self, action, snap, lang_code, wait=True):
        line = action.line()
        self.ran.append(line)
        status = FAILED if line in self.failed else DONE
        if line.startswith("open_app") and status == DONE:
            self.last_opened = "/Applications/Safari.app"
        return Result(status, line)

    def wait_front(self, path, timeout=4.0):
        self.waited.append(path)
        return self.front


class FakeSession:
    def __init__(self):
        self.reader, self.brain = FakeReader(), object()

    def handle(self, transcript, lang_code, t0=None, history=None, first_snap=None, forbid=(), look=False, permit=None,
               max_rounds=None):
        return Report(lang=lang_code, transcript=transcript)


def installed():
    return {"safari": "/Applications/Safari.app"}


def command(front=True):
    router = Router(apps_index=installed, apps_resolve=lambda name, cutoff=0.72, prefix=True: None)
    ex = FakeExecutor(front)
    lc = LiveCommand(FakeSession(), ex, router=router, log=lambda *_: None, decide=lambda note: None)
    return lc, ex


def test_the_window_waits_for_the_app_the_request_opened():
    lc, ex = command()
    lc.finish("abrí Safari y poné la ventana a la izquierda", "es")

    assert ex.ran == [SAFARI, "window left"]
    assert ex.waited == ["/Applications/Safari.app"]     # the window waited for that app to be in front
    lc.close()


def test_no_window_is_moved_when_the_opened_app_never_comes_to_the_front():
    lc, ex = command(front=False)
    rep = lc.finish("abrí Safari y poné la ventana a la izquierda", "es")

    assert ex.ran == [SAFARI]                            # nothing is moved on whatever was there
    assert rep.error
    lc.close()


def test_a_window_alone_does_not_wait_for_anything():
    lc, ex = command()
    rep = lc.finish("poné la ventana a la izquierda", "es")

    assert ex.ran == ["window left"] and ex.waited == [] and rep.error == ""
    lc.close()


class FakeRouter:
    """A router that hands back prepared clauses, so one of them can be made to fail or to open a
    folder instead of an app."""

    def __init__(self, steps):
        self.steps = steps

    def parse(self, text, code, final=False, quiet_ms=0.0, site=None):
        return list(self.steps)

    def is_task(self, steps, text, code):
        return False


def prepared(*steps):
    return [Step(index, intent, READY, line, text) for index, (intent, line, text) in enumerate(steps)]


def test_no_window_is_moved_when_the_open_before_it_failed():
    steps = prepared(("open", SAFARI, "abrí Safari"), ("window", "window left", "poné la ventana a la izquierda"))
    ex = FakeExecutor(failed={SAFARI})
    lc = LiveCommand(FakeSession(), ex, router=FakeRouter(steps), log=lambda *_: None, decide=lambda note: None)
    rep = lc.finish("abrí Safari y poné la ventana a la izquierda", "es")

    assert ex.ran == [SAFARI]                            # nothing is moved after an open that did not happen
    assert rep.error
    lc.close()


def test_no_window_is_moved_when_the_open_asked_for_another_app():
    folder = 'open_path "/Users/ana/Downloads"'
    steps = prepared(("open", SAFARI, "abrí Safari"), ("open", folder, "abrí la carpeta de descargas"),
                     ("window", "window left", "poné la ventana a la izquierda"))
    ex = FakeExecutor()
    lc = LiveCommand(FakeSession(), ex, router=FakeRouter(steps), log=lambda *_: None, decide=lambda note: None)
    rep = lc.finish("abrí Safari y abrí la carpeta de descargas y poné la ventana a la izquierda", "es")

    assert ex.ran == [SAFARI, folder]                    # the last open named no app: nothing is moved
    assert rep.error
    lc.close()
