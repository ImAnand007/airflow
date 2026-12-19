from __future__ import annotations

import time

import pytest

from runtime.executor import DONE, FAILED, REFUSED, STOPPED, Result
from runtime.fast import Router
from runtime.live import REPEAT_MAX_AGE_S, LiveCommand, LiveReport, _Run
from runtime.safety import StopFlag
from runtime.session import Report

SAFARI = 'open_app "Safari"'
BUNDLE = "com.apple.Safari"
INDEX = {"safari": "/Applications/Safari.app"}

SCROLL_DOWN = "scroll down"


class FakeReader:
    def __init__(self, bundle_id=BUNDLE):
        self.bundle_id = bundle_id

    def front(self):
        return {"name": "Safari", "bundle_id": self.bundle_id, "path": "/Applications/Safari.app"}

    def pump(self, seconds):
        pass


class FakeExecutor:
    def __init__(self, statuses=None, risks=(), front=True, on_run=None):
        self.stop, self.dry_run = StopFlag(), False
        self.browser, self.last_opened = None, None
        self.statuses, self.risks, self.front = statuses or {}, set(risks), front
        self.on_run = on_run
        self.ran, self.waited = [], []

    def run(self, action, snap, lang_code, wait=True):
        line = action.line()
        self.ran.append((line, snap))
        risk = "pay" if line in self.risks else None
        if line.startswith("open_app"):
            self.last_opened = "/Applications/Safari.app"
        if self.on_run is not None:
            self.on_run(line)
        return Result(self.statuses.get(line, DONE), line, risk=risk)

    def wait_front(self, path, timeout=4.0):
        self.waited.append(path)
        return self.front


class FakeSession:
    def __init__(self):
        self.reader, self.brain, self.calls = FakeReader(), object(), []

    def handle(self, transcript, lang_code, t0=None, history=None, first_snap=None, forbid=(), look=False, permit=None,
               max_rounds=None):
        self.calls.append(transcript)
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


def done_action(line, t=0.0, source="fast", risk=None):
    """One action of a report, the way `finish` flattens it."""
    return {"line": line, "status": DONE, "detail": "", "risk": risk, "source": source, "t": t, "t_done": t}


def test_nothing_is_repeated_when_there_is_no_last_request(commands):
    lc, ex, session = commands()
    rep = run_again(lc)
    assert ex.ran == [] and session.calls == [] and rep.actions == []


def test_nothing_is_repeated_when_the_last_request_failed(commands):
    lc, ex, _ = commands(statuses={SAFARI: FAILED})
    lc.finish("abrí Safari", "es")

    run_again(lc)
    assert ran(ex) == [SAFARI]


@pytest.mark.parametrize("status", [REFUSED, STOPPED])
def test_nothing_is_repeated_when_the_last_request_was_refused_or_stopped(commands, status):
    lc, ex, _ = commands(statuses={SAFARI: status})
    lc.finish("abrí Safari", "es")

    run_again(lc)
    assert ran(ex) == [SAFARI]


def test_nothing_is_repeated_when_an_action_carried_a_risk(commands):
    lc, ex, _ = commands(risks={SAFARI})
    rep = lc.finish("abrí Safari", "es")
    assert rep.actions[0]["risk"] == "pay"          # the risk is kept when the results are flattened

    run_again(lc)
    assert ran(ex) == [SAFARI]


def test_nothing_is_repeated_when_the_last_request_is_older_than_two_minutes(commands):
    lc, ex, _ = commands()
    lc.finish("abrí Safari", "es")
    lc.last_run.at = time.monotonic() - REPEAT_MAX_AGE_S - 1.0

    run_again(lc)
    assert ran(ex) == [SAFARI]


def test_nothing_is_repeated_when_only_a_first_part_ran(commands):
    lc, ex, _ = commands()
    rep = LiveReport(lang="es", transcript="x")
    rep.actions = [done_action(SAFARI)]

    lc._remember_run(rep, complete=False)
    run_again(lc)
    assert ran(ex) == []


def test_nothing_is_repeated_after_a_misfire(commands):
    lc, ex, _ = commands()
    rep = LiveReport(lang="es", transcript="x")
    rep.actions = [done_action(SAFARI)]
    rep.misfires = ["@brain abrí notas"]

    lc._remember_run(rep, complete=True)
    run_again(lc)
    assert ran(ex) == []


def test_a_request_that_ended_in_error_is_not_repeated(commands):
    lc, ex, _ = commands(front=False)               # the app never comes to the front
    lc.finish("abrí Safari y poné la ventana a la izquierda", "es")

    run_again(lc)
    assert ran(ex) == [SAFARI]


def test_again_does_not_repeat_in_another_app(commands):
    lc, ex, session = commands()
    lc.last_run = _Run((SCROLL_DOWN,), time.monotonic(), False, True, BUNDLE)
    lc.session.reader.bundle_id = "com.google.Chrome"

    run_again(lc)
    assert ran(ex) == []                                   # nothing repeated on another app
    assert session.calls == ["otra vez"]                   # the words go on to the cascade


def test_again_does_not_repeat_when_the_app_in_front_cannot_be_read(commands):
    lc, ex, session = commands()
    lc.last_run = _Run((SAFARI,), time.monotonic(), False, True, "")

    run_again(lc)
    assert ran(ex) == []
    assert session.calls == ["otra vez"]


def test_again_remembers_the_app_the_actions_were_sent_to(commands):
    lc, ex, session = commands()
    ex.on_run = lambda line: setattr(session.reader, "bundle_id", "com.apple.finder")

    lc.finish("bajá un poco", "es")
    assert lc.last_run.bundle_id == BUNDLE          # the scroll was sent to Safari

    run_again(lc)
    assert ran(ex) == [SCROLL_DOWN]                 # the screen is another app now: nothing is repeated


def test_a_last_request_that_names_an_element_goes_on_to_the_cascade(commands):
    lc, ex, session = commands()
    lc.last_run = _Run(("press #5",), time.monotonic(), True, True, BUNDLE)   # an id means another element now

    rep = run_again(lc)
    assert ex.ran == []                                     # the press is never replayed blindly
    assert session.calls == ["otra vez"]
    assert rep.error == ""


def test_the_remembered_lines_keep_the_order_they_ran_in(commands):
    lc, _, _ = commands()
    rep = LiveReport(lang="es", transcript="x")
    rep.actions = [                                     # grouped fast-first, as the report is built
        done_action(SAFARI, 0.0), done_action("window left", 900.0), done_action(SCROLL_DOWN, 400.0, "brain"),
    ]

    lc._remember_run(rep, complete=True)
    assert lc.last_run.lines == (SAFARI, SCROLL_DOWN, "window left")


# -- Design decision: only repeatable lines are repeated; others go to cascade
def test_a_request_that_typed_is_not_repeated(commands):
    """typing is not on the repeatable list: _repeat returns None, cascade decides."""
    lc, _, session = commands()
    lc.last_run = _Run(('type "hola"',), time.monotonic(), False, True, BUNDLE)

    run_again(lc)
    assert "type" not in " ".join(lc.ex.ran)         # nothing typed
    # the words go on to the cascade
    assert session.calls == ["otra vez"]


def test_a_request_that_scrolled_is_repeated(commands):
    """scroll is on the repeatable list: this request may be repeated."""
    lc, ex, _ = commands()
    lc.last_run = _Run(("scroll down",), time.monotonic(), False, True, BUNDLE)

    run_again(lc)
    assert ran(ex) == ["scroll down"]


def test_a_request_that_pressed_is_not_repeated(commands):
    """press is not on the repeatable list: goes to cascade."""
    lc, _, session = commands()
    lc.last_run = _Run(("press #5",), time.monotonic(), True, True, BUNDLE)

    run_again(lc)
    assert "press" not in " ".join(lc.ex.ran)
    assert session.calls == ["otra vez"]


# -- Point 3: incomplete commands are not remembered
def test_a_request_whose_brain_clause_answered_wait_is_not_remembered(commands):
    """A clause counted as complete once marked fired, but whose model answered wait and ran
    nothing, must not make the request repeatable."""
    lc, _, _ = commands()
    rep = LiveReport(lang="es", transcript="abrir notas y escribir")
    rep.actions = [done_action('open_app "Notes"', 0.0)]
    lc.fired = {0: 'open_app "Notes"', 1: "@brain"}
    lc.acted = {1: False}          # the brain answered wait: nothing executed for clause 1

    lc._remember_run(rep, complete=True)
    assert lc.last_run.clean is False


# -- Point 4: screen read after each repeated line
def test_a_repeated_line_reads_the_screen_after_every_line(commands):
    lc, ex, _ = commands()
    lc.last_run = _Run(("scroll down", "back"), time.monotonic(), False, True, BUNDLE)

    run_again(lc)
    # After each line the screen is read again
    snaps = [snap for _, snap in ex.ran]
    assert len(snaps) >= 2 and all(s is not None for s in snaps)
    # The two snapshots are different reads
    assert snaps[0] is not snaps[1]


# -- Point 5: element name check uses Action.target, not '#' in line
def test_a_line_with_a_hash_in_a_url_is_not_treated_as_naming_an_element(commands):
    lc, _, _ = commands()
    rep = LiveReport(lang="es", transcript="x")
    rep.actions = [done_action('open_url "https://example.com/page#section"', 0.0)]

    lc._remember_run(rep, complete=True)
    # The # is in the URL text, not an element id: the check uses Action.target, not '#' in line
    assert lc.last_run is not None
    assert not lc.last_run.has_ids
