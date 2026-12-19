"""One spoken command from first partial to report, with a fake executor, session and router:
the order things happen in, what stops a command, and what a revised transcript does."""
import threading
import time

import pytest
from PIL import Image

from runtime import axtree, live as live_mod, localdraft, look, target
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.executor import DONE, FAILED, REFUSED, Result
from runtime.fast import BRAIN, READY, Step
from runtime.live import LiveCommand, listen
from runtime.picturescreen import PictureScreen
from runtime.safety import StopFlag
from runtime.session import Report
from tests.vision.test_picturescreen import Pixels

NOTES, MAPS = 'open_app "Notes"', 'open_app "Maps"'


class FakeReader:
    def front(self):
        return {"name": "Notes", "path": "/Applications/Notes.app"}

    def pump(self, seconds):
        time.sleep(min(seconds, 0.01))


class FakeInput:
    def __init__(self):
        self.clicks = []

    def click(self, x: float, y: float, count: int = 1, should_stop=None) -> None:
        self.clicks.append((x, y, count))


class FakeHost:
    def __init__(self):
        self.input = FakeInput()


@pytest.fixture(autouse=True)
def fake_host():
    from runtime import host
    fake = FakeHost()
    host.set_host(fake)
    yield fake.input
    host.set_host(None)


class FakeExecutor:
    def __init__(self, statuses=None, gate=None, dry_run=False, front=True):
        self.stop, self.dry_run, self.browser, self.last_opened = StopFlag(), dry_run, None, None
        self.statuses, self.gate, self.front, self.ran = statuses or {}, gate, front, []

    def run(self, action, snap, lang, wait=True):
        if self.gate is not None:
            self.gate.wait(5)
        line = action.line()
        self.ran.append(line)
        if line.startswith("open_app"):
            self.last_opened = "/Applications/Notes.app"
        return Result(self.statuses.get(line, DONE), line)

    def wait_front(self, path, timeout=4.0):
        return self.front


class FakeSession:
    def __init__(self, actions=()):
        self.reader, self.brain, self.calls, self.actions = FakeReader(), object(), [], list(actions)
        self.planned = []                         # [(snapshot, [lines])] of the plans it was handed

    looks, seen_actions = 0, ()

    def handle(self, transcript, lang, t0=None, history=None, first_snap=None, forbid=(), look=False, permit=None,
               max_rounds=None, first_plan=None, sight=False, first_picture=None):
        self.pictures = getattr(self, "pictures", []) + [first_picture]
        rep = Report(lang=lang, transcript=transcript)
        if first_plan is not None:
            actions = list(first_plan)
            self.planned.append((first_snap, [a.line() for a in actions]))
            rep.actions = [{"line": a.line(), "status": DONE, "detail": "", "fallback": None, "risk": None,
                            "ms": 1.0, "t": 5.0} for a in actions]
            return rep
        if look:                                  # the second try, reading the window's pixels
            self.looks += 1
            rep.actions = [dict(a) for a in self.seen_actions]
            return rep
        self.calls.append((transcript, list(history or [])))
        rep.actions = [dict(a) for a in self.actions]
        return rep


class FakeRouter:
    """parse(text) answers from a table: the rules themselves are tested elsewhere."""
    _memory = None

    def __init__(self, table):
        self.table = table

    def parse(self, text, lang, final=False, quiet_ms=0.0, site=None):
        return [Step(*s) for s in self.table.get(text, [])]

    def language(self, text, code):
        return code

    def is_task(self, steps, text, code):
        return getattr(self, "tasks", False)

    def task_like(self, text, code):
        return False


@pytest.fixture(autouse=True)
def screen(monkeypatch):
    """Every read of the screen gives the same small window."""
    els = [Element(id=i, role="AXButton", kind="button", label=f"b{i}") for i in range(1, 6)]
    snap = Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes"}, window="Notes", elements=els)
    monkeypatch.setattr(axtree, "capture", lambda *a, **k: snap)
    from runtime import vision
    monkeypatch.setattr(vision, "point_at", lambda *a, **k: None)      # no vision model in these tests
    monkeypatch.setattr(live_mod, "config", lambda: {"soft_close_ms": 160, "min_word_confidence": 0.85, "scroll_search_pages": 0})
    return snap


def make(table, **kw):
    ex, session = FakeExecutor(**{k: v for k, v in kw.items() if k != "actions"}), FakeSession(kw.get("actions", ()))
    return LiveCommand(session, ex, router=FakeRouter(table), log=lambda *_: None), ex, session


def test_a_clause_for_the_brain_waits_for_the_action_before_it_and_the_window_settles():
    gate = threading.Event()
    text = "open notes and type hello"
    lc, ex, session = make({text: [(0, "open", READY, NOTES, "open notes"), (1, "other", BRAIN, None, "type hello")]}, gate=gate)
    out = []
    t = threading.Thread(target=lambda: out.append(lc.finish(text, "en")))
    t.start()
    time.sleep(0.15)
    assert session.calls == []                    # the launch is in the worker's hands: the brain has not read the screen
    gate.set()
    t.join(5)
    assert session.calls == [("type hello", [NOTES])]
    assert out[0].error == "" and out[0].used_brain


def test_the_command_stops_when_an_earlier_step_did_not_happen():
    text = "open notes and type hello"
    lc, ex, session = make({text: [(0, "open", READY, NOTES, "open notes"), (1, "other", BRAIN, None, "type hello")]},
                           statuses={NOTES: FAILED})
    rep = lc.finish(text, "en")
    assert session.calls == [] and "did not happen" in rep.error


def test_the_command_stops_when_the_app_does_not_come_to_the_front():
    text = "open notes and type hello"
    lc, ex, session = make({text: [(0, "open", READY, NOTES, "open notes"), (1, "other", BRAIN, None, "type hello")]}, front=False)
    rep = lc.finish(text, "en")
    assert session.calls == [] and "front" in rep.error


def test_the_last_clause_needs_two_different_decodes_that_agree():
    lc, ex, _ = make({"open notes": [(0, "open", READY, NOTES, "open notes")]})
    lc.update("open notes", "en", fresh=True)
    lc.update("open notes", "en", fresh=False)    # the same hypothesis again, while the silence grows
    lc.update("open notes", "en", fresh=False)
    lc.q.join()
    assert ex.ran == []
    lc.update("open notes", "en", fresh=True)
    lc.q.join()
    assert ex.ran == [NOTES]


def test_a_corrected_clause_runs_when_nothing_was_built_on_the_wrong_one():
    lc, ex, _ = make({"open notes and": [(0, "open", READY, NOTES, "open notes"), (1, "none", "wait", None, "")],
                      "open maps": [(0, "open", READY, MAPS, "open maps")]})
    lc.update("open notes and", "en")
    lc.update("open notes and", "en")
    lc.q.join()
    rep = lc.finish("open maps", "en")
    assert ex.ran == [NOTES, MAPS] and rep.misfires == [NOTES] and rep.error == ""


def test_the_rest_is_not_run_when_the_words_change_under_work_already_done():
    partial, final = "open notes and type hello and", "open maps and type hello and press send"
    lc, ex, session = make({partial: [(0, "open", READY, NOTES, "open notes"), (1, "other", BRAIN, None, "type hello"),
                                      (2, "none", "wait", None, "")],
                            final: [(0, "open", READY, MAPS, "open maps"), (1, "other", BRAIN, None, "type hello"),
                                    (2, "other", BRAIN, None, "press send")]})
    lc.update(partial, "en")
    lc.update(partial, "en")
    lc.q.join()
    rep = lc.finish(final, "en")
    assert ex.ran == [NOTES] and len(session.calls) == 1           # Maps is not opened over it, send is not pressed
    assert rep.misfires == [NOTES] and "words changed" in rep.error


def test_a_new_command_does_not_receive_the_results_of_the_one_before():
    gate = threading.Event()
    lc, ex, _ = make({"open notes and": [(0, "open", READY, NOTES, "open notes"), (1, "none", "wait", None, "")]}, gate=gate)
    lc.update("open notes and", "en")
    lc.update("open notes and", "en")
    old = lc.results
    threading.Timer(0.1, gate.set).start()
    lc.start()                                    # waits for the queued action, then starts clean
    assert [r[0] for r in old] == [NOTES] and lc.results == [] and lc.submitted == 0


def test_enter_is_sent_after_a_search_only_when_typing_was_the_last_thing_done():
    typed = {"line": 'type #2 "licuadora"', "status": DONE, "detail": "", "fallback": None, "risk": None, "ms": 5.0, "t": 10.0}
    failed = {"line": "press #3", "status": FAILED, "detail": "", "fallback": None, "risk": None, "ms": 1.0, "t": 20.0}
    table = {"search blender": [(0, "search", BRAIN, None, "search blender")]}
    lc, ex, _ = make(table, actions=[typed])
    lc.finish("search blender", "en")
    assert ex.ran == ["key enter"]
    lc, ex, _ = make(table, actions=[typed, failed])
    lc.finish("search blender", "en")
    assert ex.ran == []


def test_a_dry_run_teaches_nothing():
    class Memory:
        taught = []

        def teach(self, text, lang, resolver):
            self.taught.append(text)
            return 'open_url "https://calendar.google.com"'

    router = FakeRouter({})
    router._memory = Memory()
    router.resolve = lambda words, code: None
    lc = LiveCommand(FakeSession(), FakeExecutor(dry_run=True), router=router, log=lambda *_: None)
    rep = lc.finish("cuando digo calendario abrí google calendar", "es")
    assert Memory.taught == [] and [a["status"] for a in rep.actions] == ["dry_run"]


class FakeEndpointer:
    """start, two chunks of speech, end."""
    quiet_ms, speech_end_time = 0.0, None

    def __init__(self):
        self.events = iter(["start", None, "end"])

    def feed(self, chunk):
        return next(self.events, None)

    def close(self):
        return "end"


def test_a_command_acted_on_is_closed_even_when_the_last_decode_is_empty():
    from transcription.base import Update

    class Stream:
        def feed(self, chunk):
            return [Update(time=1.0, text="open notes and", lang="en", words=[("and", 0.99)])]

        def finish(self):
            return Update(time=1.0, text="", lang="en", words=[])

    class Backend:
        def stream(self):
            return Stream()

    table = {"open notes and": [(0, "open", READY, NOTES, "open notes"), (1, "none", "wait", None, "")]}
    lc, ex, _ = make(table)
    lc.speech_started = lambda: None
    reports = list(listen([b"a", b"b", b"c"], Backend(), lc, "en", once=True, endpointer_factory=FakeEndpointer))
    assert len(reports) == 1 and [a["line"] for a in reports[0].actions] == [NOTES]


# ------------------------------------------------------------------ the cloud behind the local brain
def action(line, status=DONE):
    return {"line": line, "status": status, "detail": "", "fallback": None, "risk": None, "ms": 1.0, "t": 5.0}


class Cloud(FakeSession):
    pass


@pytest.fixture(autouse=True)
def no_decision_log(monkeypatch):
    monkeypatch.setattr(LiveCommand, "_note", lambda self, note, route, r: None)


def with_cloud(local_actions, cloud_actions, intent="other", **kw):
    table = {"add the cheapest to the cart": [(0, intent, BRAIN, None, "add the cheapest to the cart")]}
    ex, session, cloud = FakeExecutor(**kw), FakeSession(local_actions), Cloud(cloud_actions)
    lc = LiveCommand(session, ex, router=FakeRouter(table), log=lambda *_: None, cloud=cloud)
    return lc, session, cloud


def test_a_picture_either_planner_is_given_is_told_to_the_client_as_looked():
    lc, session, cloud = with_cloud([], [])
    events = []
    lc.on_event = lambda kind, data: events.append((kind, data))

    cloud.on_picture("Figma", True)
    session.on_picture("iPhone Mirroring", False)

    assert events == [("looked", {"app": "Figma", "surface": True}),
                      ("looked", {"app": "iPhone Mirroring", "surface": False})]


def test_the_cloud_takes_a_request_the_local_brain_left_undone():
    lc, session, cloud = with_cloud([], [action("press #4")])            # the selector answered `wait`, or was not sure
    rep = lc.finish("add the cheapest to the cart", "en")
    assert len(session.calls) == 1 and len(cloud.calls) == 1
    assert [a["line"] for a in rep.actions] == ["press #4"]


def test_the_cloud_is_told_what_the_local_brain_already_did_and_takes_over_after_a_failure():
    lc, session, cloud = with_cloud([action("press #2"), action("press #9", FAILED)], [action("press #5")])
    rep = lc.finish("add the cheapest to the cart", "en")
    assert cloud.calls == [("add the cheapest to the cart", ["press #2"])]
    assert [a["line"] for a in rep.actions] == ["press #2", "press #9", "press #5"]


def test_the_cloud_is_not_asked_when_the_local_brain_did_it():
    lc, session, cloud = with_cloud([action("press #2")], [action("press #5")])
    lc.finish("add the cheapest to the cart", "en")
    assert cloud.calls == []


def test_a_sentence_with_an_unknown_verb_reaches_the_cloud_when_the_local_brain_did_nothing():
    lc, session, cloud = with_cloud([], [action("press #5")], intent="none")
    lc.finish("add the cheapest to the cart", "en")
    assert len(cloud.calls) == 1                  # the planner decides whether it is a command at all


def test_a_dry_run_never_reaches_the_cloud():
    lc, session, cloud = with_cloud([], [action("press #5")], dry_run=True)
    lc.finish("add the cheapest to the cart", "en")
    assert cloud.calls == []


# ------------------------------------------------------------------ the user's hand, for the whole command
class Watcher:
    def __init__(self):
        self.log = []

    def arm(self):
        self.log.append("arm")

    def disarm(self):
        self.log.append("disarm")


def test_the_takeover_watcher_is_armed_from_the_first_action_to_the_end_of_the_command():
    text = "open notes and type hello"
    lc, ex, session = make({text: [(0, "open", READY, NOTES, "open notes"), (1, "other", BRAIN, None, "type hello")]})
    ex.takeover = Watcher()
    lc.speech_started = lambda: None
    assert ex.takeover.log == []                  # listening alone does not arm it
    lc.finish(text, "en")
    assert ex.takeover.log == ["arm", "disarm"]   # once, around both clauses and the thinking between them
    lc.start()
    assert ex.takeover.log == ["arm", "disarm"]


def test_a_stop_during_a_command_keeps_the_rest_from_running():
    text = "open notes and type hello"
    lc, ex, session = make({text: [(0, "open", READY, NOTES, "open notes"), (1, "other", BRAIN, None, "type hello")]})
    ex.stop.set()                                 # what the watcher does when the user moves the mouse
    lc.finish(text, "en")
    assert ex.ran == [] and session.calls == []


# ------------------------------------------------------------------ who the sentence is for
class Script:
    """An endpointer that follows a script, one event per chunk."""
    quiet_ms, speech_end_time = 0.0, None

    def __init__(self, events):
        self.it, self.in_speech = iter(events), False

    def feed(self, chunk):
        ev = next(self.it, None)
        self.in_speech = True if ev == "start" else False if ev == "end" else self.in_speech
        return ev

    def close(self):
        return "end"

    def reset(self):
        pass


class Speech:
    """A backend whose partials and final text are given."""
    def __init__(self, partials, final):
        self.partials, self.final = list(partials), final

    def stream(self):
        return self

    def feed(self, chunk):
        from transcription.base import Update
        text = self.partials.pop(0) if self.partials else None
        return [Update(time=1.0, text=text, lang="es", words=[("x", 0.99)])] if text else []

    def finish(self):
        from transcription.base import Update
        return Update(time=1.0, text=self.final, lang="es", words=[])


class Key:
    """An activation in hold mode whose key follows a script, one state per chunk."""
    mode, cancelled = "hold", False

    def __init__(self, states):
        self.states = iter(states)
        self.now = False

    @property
    def open(self):
        self.now = next(self.states, self.now)
        return self.now

    def text(self, text, lang):
        return text


class WakeWord:
    mode, open, cancelled = "wake", True, False

    def text(self, text, lang):
        return text[4:].strip() if text.lower().startswith("che") else None


def hear(events, partials, final, activation, table, chunks=6):
    lc, ex, session = make(table)
    started = []
    lc.speech_started = lambda: started.append(1)
    reports = list(listen([b"x"] * chunks, Speech(partials, final), lc, "es", activation=activation,
                          endpointer_factory=lambda: Script(events)))
    return reports, ex, started


OPEN = {"abrí notas": [(0, "open", READY, NOTES, "abrí notas")]}


def test_holding_the_key_is_the_command_and_the_release_ends_it():
    # the sound detector never says "end": the release closes the utterance, with no wait for silence
    reports, ex, started = hear([None, None, "start", None, None, None], ["abrí", "abrí notas"], "abrí notas",
                                Key([False, True, True, True, False, False]), OPEN)
    assert [r.transcript for r in reports] == ["abrí notas"] and ex.ran == [NOTES] and started == [1]


def test_silence_while_the_key_is_held_is_not_sent_to_the_speech_model():
    reports, ex, started = hear([None] * 6, ["yeah"] * 6, "yeah", Key([True, True, True, False, False, False]),
                                {"yeah": [(0, "none", BRAIN, None, "yeah")]})
    assert reports == [] and started == [1]       # prepared at the press, and nothing made up from silence


def test_speech_without_the_key_is_not_a_command():
    reports, ex, started = hear(["start", None, None, "end"], ["abrí notas"] * 3, "abrí notas",
                                Key([False] * 6), OPEN)
    assert reports == [] and ex.ran == [] and started == []


def test_a_pause_while_the_key_is_held_does_not_end_the_command():
    reports, ex, _ = hear(["start", "end", "start", None, None, None], ["abrí", "abrí", "abrí notas"], "abrí notas",
                          Key([True, True, True, True, False, False]), OPEN)
    assert [r.transcript for r in reports] == ["abrí notas"]
    assert len(reports) == 1 and ex.ran == [NOTES]


def test_a_key_used_for_a_shortcut_is_not_a_request():
    key = Key([True, True, False])
    key.cancelled = True
    reports, ex, _ = hear(["start", None, None, None, None, None], ["abrí notas"], "abrí notas", key, OPEN)
    assert reports == [] and ex.ran == []


def test_only_a_sentence_that_starts_with_the_wake_phrase_is_a_command():
    events = ["start", None, None, "end"]
    reports, ex, started = hear(events, ["che", "che abrí", "che abrí notas"], "Che, abrí notas", WakeWord(), OPEN)
    assert [r.transcript for r in reports] == ["abrí notas"] and ex.ran == [NOTES] and started == [1]
    reports, ex, started = hear(events, ["abrí", "abrí notas"], "abrí notas", WakeWord(), OPEN)
    assert reports == [] and ex.ran == [] and started == []          # someone talking nearby: nothing is even prepared


# ------------------------------------------------------------------ words that are still changing
def test_a_clause_closed_by_the_next_one_waits_for_a_second_decode_that_agrees():
    wrong, right = "avris afari and", "open notes and"
    lc, ex, session = make({wrong: [(0, "none", BRAIN, None, "avris afari"), (1, "none", "wait", None, "")],
                            right: [(0, "open", READY, NOTES, "open notes"), (1, "none", "wait", None, "")]})
    lc.update(wrong, "en")
    lc.update(wrong, "en")                        # not a command we recognise: it waits for the final words
    lc.update(right, "en")                        # the first decode that says this
    lc.q.join()
    assert ex.ran == [] and session.calls == []
    lc.update(right, "en")                        # the second one agrees
    lc.q.join()
    assert ex.ran == [NOTES] and session.calls == []


def test_a_brain_clause_that_did_nothing_runs_again_with_the_corrected_words():
    partial, final = "press sent and", "press send"
    lc, ex, session = make({partial: [(0, "other", BRAIN, None, "press sent"), (1, "none", "wait", None, "")],
                            final: [(0, "other", BRAIN, None, "press send")]})
    lc.update(partial, "en")
    lc.update(partial, "en")                      # the brain is asked, and does nothing
    rep = lc.finish(final, "en")
    assert [c[0] for c in session.calls] == ["press sent", "press send"] and rep.error == ""


def test_a_private_page_is_never_sent_to_the_cloud(monkeypatch):
    lc, session, cloud = with_cloud([], [action("press #5")])
    monkeypatch.setattr(lc, "_front_url", lambda: "https://serviciosweb.afip.gob.ar/monotributo")
    lc.finish("add the cheapest to the cart", "en")
    assert cloud.calls == []
    lc, session, cloud = with_cloud([], [action("press #5")])
    monkeypatch.setattr(lc, "_front_url", lambda: "https://www.mercadolibre.com.ar/ofertas")
    lc.finish("add the cheapest to the cart", "en")
    assert len(cloud.calls) == 1


# ------------------------------------------------------------------ an app that does not describe itself
def test_the_cloud_is_asked_first_and_when_it_acts_nobody_has_to_look():
    lc, session, cloud = with_cloud([], [action("press #5")])
    session.seen_actions = [action("press #31")]
    rep = lc.finish("add the cheapest to the cart", "en")
    assert len(cloud.calls) == 1 and session.looks == 0           # the quickest way to an answer comes first
    assert [a["line"] for a in rep.actions] == ["press #5"]


def test_the_window_is_read_from_its_pixels_when_the_cloud_did_nothing():
    lc, session, cloud = with_cloud([], [])
    session.seen_actions = [action("press #31")]                     # found by reading the screen
    rep = lc.finish("add the cheapest to the cart", "en")
    assert len(cloud.calls) == 1 and session.looks == 1
    assert [a["line"] for a in rep.actions] == ["press #31"]


def skipped_as_stale(line):
    from runtime.revision import STALE_READ
    return {"line": line, "status": "stale", "detail": STALE_READ, "fallback": None, "risk": None, "ms": 0.0, "t": 6.0}


def test_a_line_skipped_as_stale_before_the_brain_said_done_does_not_send_the_clause_to_the_cloud():
    lc, session, cloud = with_cloud([action("press #2"), skipped_as_stale("press #3")], [action("press #5")])

    lc.finish("add the cheapest to the cart", "en")

    assert cloud.calls == []


def test_a_line_skipped_as_stale_before_the_brain_said_done_does_not_make_it_look_again():
    lc, ex, session = make({"add it": [(0, "other", BRAIN, None, "add it")]},
                           actions=[action("press #2"), skipped_as_stale("press #3")])

    lc.finish("add it", "en")

    assert session.looks == 0 and ex.ran == []


# ------------------------------------------------------------------ further down the page
class Finds(FakeSession):
    """A local brain that finds what was asked for on its third look at the page."""
    def handle(self, transcript, lang, t0=None, history=None, first_snap=None, forbid=(), look=False, permit=None, max_rounds=None):
        rep = super().handle(transcript, lang, t0, history, first_snap, forbid, look)
        if not look and len(self.calls) == 3:
            rep.actions = [action("press #9")]
        return rep


PAGES = {"soft_close_ms": 160, "min_word_confidence": 0.85, "scroll_search_pages": 3}


def test_without_a_cloud_model_the_agent_scrolls_down_to_look_for_it(monkeypatch):
    monkeypatch.setattr(live_mod, "config", lambda: PAGES)
    table = {"open my channel": [(0, "other", BRAIN, None, "open my channel")]}
    ex, session = FakeExecutor(), Finds()
    lc = LiveCommand(session, ex, router=FakeRouter(table), log=lambda *_: None)
    rep = lc.finish("open my channel", "en")
    assert ex.ran == ["scroll down", "scroll down"] and [a["line"] for a in rep.actions] == ["press #9"]


def test_the_page_is_put_back_when_it_was_not_found(monkeypatch):
    monkeypatch.setattr(live_mod, "config", lambda: PAGES)
    table = {"open my channel": [(0, "other", BRAIN, None, "open my channel")]}
    ex, session = FakeExecutor(), FakeSession()
    lc = LiveCommand(session, ex, router=FakeRouter(table), log=lambda *_: None)
    lc.finish("open my channel", "en")
    assert ex.ran == ["scroll down"] * 3 + ["scroll up"] * 3


# ------------------------------------------------------------------ a control that is only an icon
def test_an_icon_found_by_looking_is_pressed_when_nothing_with_a_name_answered(monkeypatch):
    from runtime import vision
    from runtime.axtree import Element
    icon = Element(id=99, role="AXButton", kind="button", label="tap the bell", frame=[10.0, 10.0, 24.0, 24.0], seen=True)
    monkeypatch.setattr(vision, "point_at", lambda snap, reader, text: icon)
    lc, session, cloud = with_cloud([], [])
    rep = lc.finish("add the cheapest to the cart", "en")
    assert lc.ex.ran == ["press #99 12 12"] and len(cloud.calls) == 1
    assert rep.actions[-1]["detail"] == "pointed at on the screen"


# ------------------------------------------------------------------ a no ends the whole command
def song_list(monkeypatch):
    rows = [Element(id=1, role="AXRow", kind="row", label="Song one", frame=[0.0, 0.0, 200.0, 20.0])]
    snap = Snapshot(app={"bundle_id": "com.apple.Music", "name": "Music"}, window="Music", elements=rows)
    monkeypatch.setattr(axtree, "capture", lambda *a, **k: snap)
    monkeypatch.setattr(live_mod, "config", lambda: {"soft_close_ms": 160, "min_word_confidence": 0.85,
                                                     "scroll_search_pages": 0, "result_wait_s": 0.0})   # a list, not a page


class KeptReads:
    """App watches that hold a read from before the list moved, and would give it again."""
    def __init__(self, kept):
        self.kept = kept

    def fresh(self, pid, window=None):
        return self.kept

    def watch(self, pid):
        raise AssertionError("nothing is read through the watches here")

    def store(self, pid, snapshot, mark=None):
        raise AssertionError("nothing is read through the watches here")


def kept_before_scrolling(session, snap):
    """The session hears the front app and keeps `snap` as its last read, still good by every condition."""
    from runtime import reuse
    snap.stats[reuse.READ_UNDER] = reuse.conditions_now()
    session.watches = KeptReads(snap)
    session._listen = lambda snap, front=False: (object(), 1)
    session.reader.front = lambda: {"name": "Music", "pid": 42}


def test_the_nth_row_is_chosen_on_a_fresh_read_not_on_one_kept_from_before(monkeypatch, fake_host):
    song_list(monkeypatch)                         # now: "Song one" is #1
    text = "open the first one"
    lc, ex, session = make({text: [(0, "open", BRAIN, None, text, 1)]})
    kept_before_scrolling(session, Snapshot(app={"bundle_id": "com.apple.Music", "name": "Music", "pid": 42}, window="Music",
                                            elements=[Element(id=1, role="AXButton", kind="button", label="Back"),
                                                      Element(id=2, role="AXRow", kind="row", label="Song zero")]))
    monkeypatch.setattr(lc, "_front_url", lambda: None)

    lc.finish(text, "en")

    assert ex.ran == ["press #1"] and fake_host.clicks == [(100.0, 10.0, 2)]


def test_a_no_to_the_nth_result_ends_the_command(monkeypatch):
    song_list(monkeypatch)
    text = "open the first one and open maps"
    lc, ex, _ = make({text: [(0, "open", BRAIN, None, "open the first one", 1), (1, "open", READY, MAPS, "open maps")]},
                     statuses={"press #1": REFUSED})
    monkeypatch.setattr(lc, "_front_url", lambda: None)

    rep = lc.finish(text, "en")

    assert ex.ran == ["press #1"] and rep.refused and lc.halted == "the user said no"


def test_a_no_to_the_result_a_play_opens_ends_the_command(monkeypatch):
    song_list(monkeypatch)
    url = 'open_url "https://www.youtube.com/results?search_query=shakira"'
    text = "play shakira and open maps"
    lc, ex, _ = make({text: [(0, "play", READY, url, "play shakira", 0, "", 1), (1, "open", READY, MAPS, "open maps")]},
                     statuses={"press #1": REFUSED})
    monkeypatch.setattr(lc, "_settle", lambda: "")
    monkeypatch.setattr(lc, "_front_url", lambda: None)

    rep = lc.finish(text, "en")

    assert MAPS not in ex.ran and rep.refused


def test_a_no_to_a_control_found_by_looking_does_not_scroll_and_ask_again(monkeypatch):
    from runtime import vision
    icon = Element(id=99, role="AXButton", kind="button", label="the bell", frame=[10.0, 10.0, 24.0, 24.0], seen=True)
    monkeypatch.setattr(vision, "point_at", lambda snap, reader, text: icon)
    monkeypatch.setattr(live_mod, "config", lambda: PAGES)
    table = {"open my channel": [(0, "other", BRAIN, None, "open my channel")]}
    ex, session = FakeExecutor(statuses={"press #99 12 12": REFUSED}), FakeSession()
    lc = LiveCommand(session, ex, router=FakeRouter(table), log=lambda *_: None)

    rep = lc.finish("open my channel", "en")

    assert ex.ran == ["press #99 12 12"] and rep.refused and lc.halted == "the user said no"


def test_a_no_to_the_enter_that_sends_a_search_ends_the_command():
    typed = {"line": 'type #2 "blender"', "status": DONE, "detail": "", "fallback": None, "risk": None, "ms": 5.0, "t": 10.0}
    text = "search blender and open maps"
    table = {text: [(0, "search", BRAIN, None, "search blender"), (1, "open", READY, MAPS, "open maps")]}
    lc, ex, _ = make(table, actions=[typed], statuses={"key enter": REFUSED})

    rep = lc.finish(text, "en")

    assert ex.ran == ["key enter"] and rep.refused


# ------------------------------------------------------------------ tasks done the same way every time
def test_a_recipe_runs_its_lines_in_order_and_stops_at_the_first_that_fails():
    lines = ('open_app "Notes"', "key cmd+n", 'type "comprar yerba"')
    table = {"anotá comprar yerba": [(0, "recipe", READY, None, "anotá comprar yerba", 0, "", 0, lines)]}
    lc, ex, session = make(table)
    rep = lc.finish("anotá comprar yerba", "es")
    assert ex.ran == list(lines) and session.calls == [] and rep.error == ""
    lc, ex, session = make(table, statuses={"key cmd+n": FAILED})
    rep = lc.finish("anotá comprar yerba", "es")
    assert ex.ran == list(lines[:2]) and "did not happen" in rep.error      # nothing is typed into the wrong place


def test_play_searches_and_then_opens_the_first_result(monkeypatch):
    url = 'open_url "https://www.youtube.com/results?search_query=shakira"'
    table = {"reproducí shakira": [(0, "play", READY, url, "reproducí shakira", 0, "", 1)]}
    lc, ex, session = make(table)
    monkeypatch.setattr(lc, "_settle", lambda: "")
    asked = []
    monkeypatch.setattr(lc, "_nth_result", lambda step, lang, t0: asked.append(step.ordinal))
    lc.finish("reproducí shakira", "es")
    assert ex.ran == [url] and asked == [1] and session.calls == []          # no model, local or cloud, is asked


# ------------------------------------------------------------------ a verb the recogniser mangled
def test_what_an_unrecognised_sentence_opens_must_have_been_named(monkeypatch):
    from runtime import apps
    from runtime.actions import parse_line
    monkeypatch.setattr(apps, "resolve", lambda name, **k: ("/System/Applications/Calculator.app", "exact") if "alcula" in name else None)
    monkeypatch.setattr(apps, "index", lambda: {"calculator": "/System/Applications/Calculator.app", "calculadora": "/System/Applications/Calculator.app"})
    assert LiveCommand._named("Abr la calculadora", parse_line('open_app "Calculator"'))          # named, in the user's language
    assert not LiveCommand._named("Aurisa Fari", parse_line('open_app "Calculator"'))             # a guess from noise


# ------------------------------------------------------------------ a task is planned whole
def test_a_task_runs_its_ready_start_and_hands_the_whole_request_to_the_planner():
    text = "open notes and copy the title and paste it in a new note"
    table = {text: [(0, "open", READY, NOTES, "open notes"), (1, "other", BRAIN, None, "copy the title"), (2, "other", BRAIN, None, "paste it in a new note")]}
    ex, session, cloud = FakeExecutor(), FakeSession([]), Cloud([action("press #5")])
    router = FakeRouter(table)
    router.tasks = True
    lc = LiveCommand(session, ex, router=router, log=lambda *_: None, cloud=cloud)
    lc.finish(text, "en")
    assert ex.ran[0] == NOTES                                  # what the rules resolve still starts at once
    assert session.calls == []                                 # the selector is not asked to guess a step of a plan
    assert cloud.calls == [(text, [NOTES])]                    # the planner gets the whole request and what was done


# ------------------------------------------------------------------ the queue's completion futures
class GatedExecutor(FakeExecutor):
    """Reports when the worker really enters the action, and blocks there until released."""
    def __init__(self, **kw):
        super().__init__(**kw)
        self.entered = threading.Event()

    def run(self, action, snap, lang, wait=True):
        self.entered.set()
        return super().run(action, snap, lang, wait)


def test_a_brain_clause_waits_for_the_worker_even_after_the_queue_is_empty():
    gate = threading.Event()
    text = "open notes and type hello"
    ex = GatedExecutor(gate=gate)
    session = FakeSession()
    lc = LiveCommand(session, ex, router=FakeRouter({text: [(0, "open", READY, NOTES, "open notes"),
                                                            (1, "other", BRAIN, None, "type hello")]}),
                     log=lambda *_: None)
    out = []
    t = threading.Thread(target=lambda: out.append(lc.finish(text, "en")))
    t.start()
    assert ex.entered.wait(5)
    time.sleep(0.05)
    assert lc.q.empty() and not lc._pending[0].done()      # the worker took the launch, and is still in it
    assert session.calls == [] and lc.results == []
    gate.set()
    t.join(5)
    assert session.calls == [("type hello", [NOTES])]
    assert out[0].error == ""


def test_cancel_cancels_unstarted_jobs_and_waits_for_the_running_one():
    gate, entered = threading.Event(), threading.Event()

    class Blocking(FakeExecutor):
        def run(self, action, snap, lang, wait=True):
            if not entered.is_set():
                entered.set()
                gate.wait(5)
            return super().run(action, snap, lang, wait)

    ex = Blocking()
    lc = LiveCommand(FakeSession(), ex, router=FakeRouter({}), log=lambda *_: None)
    lc._submit(NOTES, "en")
    lc._submit(MAPS, "en")
    assert entered.wait(5)
    done = threading.Event()
    threading.Thread(target=lambda: (lc.cancel(), done.set()), daemon=True).start()
    time.sleep(0.05)
    assert not done.is_set()                     # the running launch is awaited, not abandoned
    gate.set()
    assert done.wait(5)
    assert ex.ran == [NOTES]                     # the unstarted second action never ran
    lc.close()
    assert not lc._worker.is_alive()


def test_a_native_two_clause_path_settles_on_snapshots_without_fingerprinting_them(monkeypatch):
    text = "open notes and type hello"
    reads = []

    def capture(*a, **k):
        reads.append(1)
        # First a screen that is not ready yet, then the settled window: wait_stable must hand
        # the Snapshot itself to accept(), not a fingerprint tuple.
        if len(reads) < 3:
            return Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes"}, window="Notes",
                            elements=[Element(id=1, role="AXButton", kind="button", label="b1")])
        return Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes"}, window="Notes",
                        elements=[Element(id=i, role="AXButton", kind="button", label=f"b{i}") for i in range(1, 6)])

    monkeypatch.setattr(axtree, "capture", capture)
    lc, ex, session = make({text: [(0, "open", READY, NOTES, "open notes"), (1, "other", BRAIN, None, "type hello")]})
    rep = lc.finish(text, "en")
    assert len(reads) >= 3 and ex.ran == [NOTES]
    assert session.calls == [("type hello", [NOTES])] and rep.error == ""


class _Backend:
    def __init__(self, factory):
        self.factory = factory

    def stream(self):
        return self.factory()


class BlankFinalStream:
    """Two decodes fire the launch, then a blank decode arrives before a blank final."""
    def __init__(self):
        self.feeds = 0

    def feed(self, chunk):
        from transcription.base import Update
        self.feeds += 1
        if self.feeds <= 2:
            return [Update(time=1.0, text="open notes and", lang="en", words=[("and", 0.99)])]
        return [Update(time=1.0, text="", lang="en", words=[])]

    def finish(self):
        from transcription.base import Update
        return Update(time=1.0, text="", lang="en", words=[])


def test_a_blank_update_before_a_blank_final_still_closes_the_fired_command():
    table = {"open notes and": [(0, "open", READY, NOTES, "open notes"), (1, "none", "wait", None, "")]}
    lc, ex, _ = make(table)
    lc.speech_started = lambda: None
    reports = list(listen([b"x", b"y", b"z"], _Backend(BlankFinalStream), lc, "en", once=True,
                          endpointer_factory=lambda: Script(["start", None, "end"])))
    assert len(reports) == 1 and ex.ran == [NOTES]


class FailingFinalStream(BlankFinalStream):
    """Fires the launch, then the final decode fails."""
    def finish(self):
        raise RuntimeError("decoder failed")


def test_a_failed_final_decode_finalizes_the_command_instead_of_ending_listening():
    table = {"open notes and": [(0, "open", READY, NOTES, "open notes"), (1, "none", "wait", None, "")]}
    lc, ex, _ = make(table)
    lc.speech_started = lambda: None
    events = []
    lc.on_event = lambda kind, data: events.append(kind)
    reports = list(listen([b"x", b"y", b"z"], _Backend(FailingFinalStream), lc, "en", once=True,
                          endpointer_factory=lambda: Script(["start", None, "end"])))
    assert len(reports) == 1 and ex.ran == [NOTES]
    assert "decoder failed" in reports[0].error and "error" in events


def test_an_interrupted_source_finalizes_the_utterance_and_drains_its_jobs():
    table = {"open notes and": [(0, "open", READY, NOTES, "open notes"), (1, "none", "wait", None, "")]}
    lc, ex, _ = make(table)
    lc.speech_started = lambda: None
    reports = list(listen([b"x", b"y"], _Backend(BlankFinalStream), lc, "en", once=True,
                          endpointer_factory=lambda: Script(["start", None, None])))
    assert len(reports) == 1 and ex.ran == [NOTES]
    assert not any(f and not f.done() for f in lc._pending)


def test_a_stopping_service_does_not_clear_stop_on_a_new_utterance():
    table = {"open notes and": [(0, "open", READY, NOTES, "open notes"), (1, "none", "wait", None, "")]}
    lc, ex, _ = make(table)
    lc.speech_started = lambda: None
    lc.ex.stop.set()
    reports = list(listen([b"x", b"y", b"z"], _Backend(BlankFinalStream), lc, "en", once=True,
                          should_stop=lambda: True, endpointer_factory=lambda: Script(["start", None, "end"])))
    assert reports == [] and ex.ran == [] and lc.ex.stop.is_set()


# ------------------------------------------------------------------ a request asked before, in the same place
class FinishedCloud(Cloud):
    """A cloud planner that looked again after its steps and said there is nothing left to do."""

    def handle(self, *a, **kw):
        rep = super().handle(*a, **kw)
        rep.finished = True
        return rep


def remembering(tmp_path, cloud_actions, text="go to my profile", remembers=True, urls=("https://github.com/", "https://github.com/octocat")):
    from runtime.plancache import PlanCache
    table = {text: [(0, "other", BRAIN, None, text)]}
    ex, session, cloud = FakeExecutor(), FakeSession([]), FinishedCloud(cloud_actions)
    router = FakeRouter(table)
    router.remembers = lambda t, c: remembers
    plans = PlanCache(path=str(tmp_path / "plans.json"))
    lc = LiveCommand(session, ex, router=router, log=lambda *_: None, cloud=cloud, plans=plans)
    lc._front_url = lambda: urls[1] if cloud.calls else urls[0]       # the page changes once the planner has acted
    lc._private_front = lambda: False
    return lc, ex, session, cloud, plans


def test_where_a_planned_request_ended_is_gone_to_directly_the_next_time(tmp_path):
    lc, ex, session, cloud, plans = remembering(tmp_path, [action("press #7"), action("press #12")])
    lc.finish("go to my profile", "en")
    assert len(cloud.calls) == 1 and [p.url for p in plans.items()] == ["https://github.com/octocat"]

    lc._front_url = lambda: "https://github.com/"
    lc.start()
    rep = lc.finish("go to my profile", "en")
    assert len(cloud.calls) == 1 and len(session.calls) == 1       # nobody was asked the second time
    assert ex.ran[-1] == 'open_url "https://github.com/octocat"'
    assert [a["detail"] for a in rep.actions] == ["remembered"]
    assert plans.items()[0].uses == 1


def test_a_request_for_what_changes_every_day_is_not_remembered(tmp_path):
    lc, ex, session, cloud, plans = remembering(tmp_path, [action("press #7")], text="open the latest video", remembers=False)
    lc.finish("open the latest video", "en")
    assert len(cloud.calls) == 1 and plans.items() == []


def test_an_answer_is_never_remembered(tmp_path):
    lc, ex, session, cloud, plans = remembering(tmp_path, [action("press #7")])
    original = cloud.handle

    def answering(*a, **kw):
        rep = original(*a, **kw)
        rep.answer = "It is octocat"
        return rep
    cloud.handle = answering
    lc.finish("go to my profile", "en")
    assert plans.items() == []


def test_a_remembered_plan_that_no_longer_works_is_forgotten_and_the_request_is_asked_again(tmp_path):
    lc, ex, session, cloud, plans = remembering(tmp_path, [action("press #7")])
    lc.finish("go to my profile", "en")
    assert len(plans.items()) == 1
    ex.statuses['open_url "https://github.com/octocat"'] = "failed"
    lc._front_url = lambda: "https://github.com/octocat" if len(cloud.calls) >= 2 else "https://github.com/"
    lc.start()
    lc.finish("go to my profile", "en")
    assert len(cloud.calls) == 2                                     # asked again, as if it had never been remembered


def test_nothing_is_remembered_in_a_place_that_is_the_persons_own(tmp_path):
    lc, ex, session, cloud, plans = remembering(tmp_path, [action("press #7")],
                                                urls=("https://mail.google.com/", "https://mail.google.com/mail/u/0/#settings"))
    lc.finish("go to my profile", "en")
    assert plans.items() == []


# ------------------------------------------------------------------ the finer address of the same results replaces the first
def test_search_then_sort_goes_once_to_the_sorted_results():
    base = 'open_url "https://www.ebay.com/sch/i.html?_nkw=keyboard"'
    finer = 'open_url "https://www.ebay.com/sch/i.html?_nkw=keyboard&_sop=15"'
    text = "search ebay for keyboard and sort by lowest price"
    table = {text: [(0, "search", READY, base, "search ebay for keyboard"), (1, "other", READY, finer, "sort by lowest price")]}
    ex = FakeExecutor()
    lc = LiveCommand(FakeSession([]), ex, router=FakeRouter(table), log=lambda *_: None)
    lc.finish(text, "en")
    assert ex.ran == [finer]


def test_two_different_pages_are_both_gone_to():
    a, b = 'open_url "https://example.com"', 'open_url "https://example.org"'
    text = "open example.com and then example.org"
    table = {text: [(0, "open", READY, a, "open example.com"), (1, "open", READY, b, "then example.org")]}
    ex = FakeExecutor()
    lc = LiveCommand(FakeSession([]), ex, router=FakeRouter(table), log=lambda *_: None)
    lc.finish(text, "en")
    assert ex.ran == [a, b]


def test_a_page_of_the_same_site_does_not_count_as_its_home_having_arrived():
    """Going from github.com/someone to github.com: the old address starts with the new one, and
    the old page, read as if it were the new one, once made a planner say the request was done."""
    ex = FakeExecutor()
    lc = LiveCommand(FakeSession([]), ex, router=FakeRouter({}), log=lambda *_: None)
    lc.site0, lc.navs = "https://github.com/someone", ["https://github.com"]
    seen = iter(["https://github.com/someone", "https://github.com/someone", "https://github.com/"])
    lc._front_url = lambda: next(seen, "https://github.com/")
    assert lc._wait_navigation(2.0) is True
    assert next(seen, None) is None                      # it waited until the address had changed


def test_an_exception_in_a_fast_action_does_not_crash_the_report():
    """Point 1: the worker's exception branch (5 fields) and finish() (6 fields) must agree."""

    class Throwing(FakeExecutor):
        def run(self, action, snap, lang, wait=True):
            line = action.line()
            self.ran.append(line)
            if line.startswith("open_app"):
                self.last_opened = "/Applications/Notes.app"
            if "raise" in line:
                raise ValueError("simulated failure")
            return Result(self.statuses.get(line, DONE), line)

    ex = Throwing()
    session = FakeSession([])
    table = {"open notes": [(0, "open", READY, 'open_app "Notes_raise"', "open notes")]}
    lc = LiveCommand(session, ex, router=FakeRouter(table), log=lambda *_: None, decide=lambda note: None)
    rep = lc.finish("open notes", "en")
    assert any(a.get("status") == "failed" for a in rep.actions)
    lc.close()


def test_that_was_wrong_forgets_the_last_remembered_plan(tmp_path):
    lc, ex, session, cloud, plans = remembering(tmp_path, [action("press #7")])
    lc.finish("go to my profile", "en")
    assert len(plans.items()) == 1
    lc.router.table["that was wrong"] = [(0, "recipe", READY, None, "that was wrong", 0, "", 0, ("@forget", 'answer "Done, I forgot it."'))]
    lc.start()
    rep = lc.finish("that was wrong", "en")
    assert plans.items() == []
    assert rep.answer == "Done, I forgot it."


# ------------------------------------------------------------------ the user's own data and a spoken password

def test_a_spoken_password_is_masked_before_any_rule_sees_it():
    lc, ex, session = make({})
    lc.speech_started()

    lc.update("la contraseña es hunter2", "es")

    assert ex.vault is not None
    assert ex.vault.fill("{secret.1}") == ("hunter2", True)
    lc.close()


def test_a_password_keeps_its_number_from_a_partial_to_the_final():
    lc, ex, session = make({})
    lc.speech_started()

    lc.update("la contraseña es hunter2", "es")
    assert ex.vault.fill("{secret.1}") == ("hunter2", True)

    rep = lc.finish("la contraseña es hunter2 y nada más", "es")

    assert rep.transcript == "la contraseña es {secret.1} y nada más"
    assert "hunter2" not in str(rep.__dict__)
    assert ex.vault.fill("{secret.1}") == ("hunter2", True)
    lc.close()


def test_a_said_password_never_reaches_the_report_or_a_decision_note(monkeypatch):
    masked = "la contraseña es {secret.1}"
    seen: list = []
    monkeypatch.setattr(LiveCommand, "_note", lambda self, note, route, r: seen.append(dict(note)))
    lc, ex, session = make({masked: [(0, "other", BRAIN, None, masked)]})
    lc.speech_started()

    rep = lc.finish("la contraseña es hunter2", "es")

    assert rep.transcript == masked
    assert "hunter2" not in str(rep.__dict__)
    assert seen and all("hunter2" not in str(note) for note in seen)
    assert session.calls == [(masked, [])]
    lc.close()


def test_a_recipe_says_what_each_step_does_and_which_one_it_is():
    out = []
    lc, ex, _session = make({})
    ex.run = lambda action, snap, lang, wait=True: Result(DONE, action.line(), label="Enviar", app="Mail")
    lc.on_event = lambda kind, data: out.append((kind, data))

    lc._recipe(Step(0, "recipe", READY, None, "find", recipe=('key cmd+f', 'type "x"')), "en")

    actions = [data for kind, data in out if kind == "action"]
    assert [action["step"] for action in actions] == [1, 2]
    assert all(action["of"] == 2 for action in actions)
    assert actions[0]["description"] == "Pressing keys" and actions[0]["app"] == "Mail"
    assert actions[1]["description"] == "Typing" and "x" not in actions[1]["description"]


def test_clearing_the_history_forgets_the_plans_the_last_run_and_the_decisions(tmp_path):
    from runtime.plancache import PlanCache
    plans = PlanCache(str(tmp_path / "plans.json"))
    plans.learn("abrí mi perfil", "github.com", "es", [{"line": "scroll down", "status": DONE}],
                "https://github.com", "https://github.com/profile")
    lc = LiveCommand(FakeSession(), FakeExecutor(), router=FakeRouter({}), log=lambda *_: None, plans=plans,
                     decide=lambda note: None, forget=lambda: 2)
    lc.last_run = object()

    entries = lc.clear_history()

    assert entries == 1 + 1 + 2
    assert lc.plans.items() == [] and lc.last_run is None
    lc.close()


# ------------------------------------------------------------------ the labels on screen reach the speech model
class PreferringStream:
    def __init__(self):
        self.preferred: list[list[str]] = []

    def prefer(self, words: list[str]) -> None:
        self.preferred.append(words)

    def feed(self, chunk):
        return []

    def finish(self):
        from transcription.base import Update
        return Update(time=1.0, text="", lang="es", words=[])


class OneStreamBackend:
    def __init__(self, stream: PreferringStream):
        self.made = stream

    def stream(self) -> PreferringStream:
        return self.made


class HeldKey:
    mode, open, cancelled = "hold", True, False

    def text(self, text, lang):
        return text


def live_seeing(label: str) -> LiveCommand:
    lc, _, _ = make({})
    screen = Snapshot(app={"name": "Notes"}, elements=[Element(id=1, role="AXButton", kind="button", label=label)])

    def started():
        lc.pre_snap = screen

    lc.speech_started = started
    return lc


def speech(loud_chunks: int = 3, quiet_chunks: int = 8):
    import numpy as np
    quiet, loud = np.zeros(1280, dtype=np.float32), np.full(1280, 0.2, dtype=np.float32)
    return [quiet] + [loud] * loud_chunks + [quiet] * quiet_chunks


def test_the_labels_on_screen_reach_the_speech_model_once_per_utterance():
    stream = PreferringStream()

    list(listen(speech(), OneStreamBackend(stream), live_seeing("Nueva nota"), "es", once=True))

    assert stream.preferred == [["Nueva nota"]]


def test_a_held_key_hands_the_screen_read_at_the_press_to_the_stream():
    stream, key = PreferringStream(), HeldKey()

    def chunks():
        for index, chunk in enumerate(speech()):
            key.open = index < 5
            yield chunk

    list(listen(chunks(), OneStreamBackend(stream), live_seeing("Bariloche"), "es", once=True, activation=key))

    assert stream.preferred == [["Bariloche"]]


BOARD_APP = {"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 7}
BOARD = Binding("board", (0,), "drawing", "https://example.org/board")
BOARD_WINDOW_NUMBER = 7
READ_MARK = 4


def drawn_page() -> Snapshot:
    return Snapshot(app=BOARD_APP.copy(), window="Board", elements=[
        Element(1, "AXImage", "canvas", "drawing surface 1200 wide 700 high", frame=[0.0, 100.0, 1200.0, 700.0], in_web=True),
        *[Element(i, "AXButton", "button", name, frame=[10.0 * i, 10.0, 30.0, 30.0]) for i, name in enumerate(("Reload", "Share", "This button also zooms the window"), 2)]])


def arm_pre_read(command: LiveCommand, snapshot: Snapshot, reader, watch) -> None:
    """Make the snapshot the read taken when speech began, with its app watch and focused window."""
    heard = (watch, READ_MARK)
    actions_before = axtree.actions_count()
    window = target.window_of(reader, int(snapshot.app["pid"]))
    command.session.reader = reader
    command.pre_snap = snapshot
    command.pre_heard = (heard, actions_before)
    command.pre_read = localdraft.record(snapshot, heard, actions_before, (window, window))


@pytest.mark.parametrize("said, asked_locally", [("press the black cross", 0), ("press the pause button", 0), ("press share", 1)])
def test_what_can_only_be_seen_is_not_asked_of_the_selector(monkeypatch, request, said, asked_locally):
    monkeypatch.setenv("FREEFALL_LOOK", "1")
    table = {said: [(0, "other", BRAIN, None, said)]}
    ex, session, cloud = FakeExecutor(), FakeSession([]), Cloud([action("press #1 300 200")])
    lc = LiveCommand(session, ex, router=FakeRouter(table), log=lambda *_: None, cloud=cloud)
    prepare_board(lc, request)

    lc.finish(said, "en")

    assert len(session.calls) == asked_locally and len(cloud.calls) == 1


class Watch:
    def __init__(self, changed, pid=BOARD_APP["pid"]):
        self.changed, self.pid, self.alive = changed, pid, True

    def changed_since(self, mark):
        return self.changed

    def has_reported(self, mark):
        return self.alive and mark > 0


class BoardAccessibility:
    def app_element(self, pid: int) -> int:
        """Identify the simulated browser process."""
        return pid

    def attr_raw(self, handle: object, name: str) -> object:
        """Expose the focused window and its document."""
        return {
            (BOARD_APP["pid"], "AXFocusedWindow"): BOARD.window,
            (BOARD.window, "AXChildren"): [BOARD.page],
        }[handle, name]

    def attr(self, handle: object, name: str) -> object:
        """Match the exact pixel window and page URL."""
        return {
            (BOARD.window, "AXWindowNumber"): BOARD_WINDOW_NUMBER,
            (BOARD.window, "AXDocument"): BOARD.url,
            (BOARD.page, "AXURL"): BOARD.url,
        }[handle, name]


class BoardReader(FakeReader):
    ax = BoardAccessibility()

    def actual_front(self) -> dict[str, object]:
        """Report the browser that owns the drawing."""
        return BOARD_APP.copy()

    front = actual_front


class BoardScreen(PictureScreen):
    def read(self) -> Snapshot:
        """Supply a fresh synthetic accessibility read for each request check."""
        snapshot = drawn_page()
        snapshot.binding = BOARD

        return snapshot


def prepare_board(command: LiveCommand, request: pytest.FixtureRequest, words: str = "Draw") -> Watch:
    """Capture the pinned board through the command's own picture request."""
    request.addfinalizer(command.close)
    reader, watch = BoardReader(), Watch(False)
    command.session.reader = reader
    command.session._listen = lambda snapshot, front=False: (watch, READ_MARK)
    assert target.pin_window(reader) is not None

    pixels = Pixels(words)
    pixels.frame = [0.0, 0.0, 1200.0, 800.0]
    pixels.image = Image.new("RGB", (1200, 800))
    screen = BoardScreen(reader, look.is_enabled, lambda: pixels)
    command.picture_request.screen = screen
    snapshot = screen.read()
    arm_pre_read(command, snapshot, reader, watch)
    command.pre_sight = command._see_ahead(snapshot)
    assert command.pre_sight is not None

    return watch


@pytest.mark.parametrize("changed", [False, True])
def test_the_picture_taken_while_the_user_spoke_is_used_only_if_the_app_reported_no_change(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, changed: bool,
) -> None:
    monkeypatch.setenv("FREEFALL_LOOK", "1")
    said = "press the black cross"
    ex, session, cloud = FakeExecutor(), FakeSession([]), Cloud([action("press #1 300 200")])
    router = FakeRouter({said: [(0, "other", BRAIN, None, said)]})
    lc = LiveCommand(session, ex, router=router, log=lambda *_: None, cloud=cloud)
    watch = prepare_board(lc, request)
    picture = lc.pre_sight[0].result(timeout=2)
    assert picture is not None

    watch.changed = changed
    lc.finish(said, "en")

    assert cloud.pictures == [None if changed else picture]


# ------------------------------------------------------------------ heard while a command runs
class Sentences:
    """A backend whose streams hear, in turn, the given sentences; every decode is the whole sentence."""

    def __init__(self, *texts):
        self.texts, self.streams = list(texts), 0

    def stream(self):
        text = self.texts[self.streams] if self.streams < len(self.texts) else ""
        self.streams += 1
        return SaidStream(text)


class SaidStream:
    def __init__(self, text):
        self.text = text

    def feed(self, chunk):
        from transcription.base import Update
        return [Update(time=1.0, text=self.text, lang="es", words=[("x", 0.99)])]

    def finish(self):
        from transcription.base import Update
        return Update(time=1.0, text=self.text, lang="es", words=[])


def sentence(loud_chunks: int = 3, quiet_chunks: int = 7):
    """One sentence as audio: a few loud chunks, then the silence that ends it."""
    import numpy as np
    return [np.full(1280, 0.2, dtype=np.float32)] * loud_chunks + [np.zeros(1280, dtype=np.float32)] * quiet_chunks


def opening(table):
    lc, ex, session = make(table)
    lc.speech_started = lambda: None
    return lc, ex, session


def wait_until(condition, timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.005)


def test_the_audio_is_still_read_while_a_command_is_carried_out():
    lc, _, _ = opening({})
    read_during_the_command = threading.Event()
    lc.finish = lambda text, lang, t_end=None: live_mod.LiveReport(
        lang=lang, transcript=text, error="" if read_during_the_command.wait(2) else "nothing was read")

    def source():
        yield from sentence()
        read_during_the_command.set()               # asked for a chunk while finish is still waiting
        yield from sentence(0, 3)

    reports = list(listen(source(), Sentences("abrí notas"), lc, "es"))

    assert [(r.transcript, r.error) for r in reports] == [("abrí notas", "")]


def test_a_sentence_said_while_a_command_runs_is_heard_after_it_with_the_same_reports():
    gate = threading.Event()
    lc, ex, _ = make({"abrí notas": [(0, "open", READY, NOTES, "abrí notas")],
                      "abrí mapas": [(0, "open", READY, MAPS, "abrí mapas")]}, gate=gate)
    lc.speech_started = lambda: None

    def source():
        yield from sentence()
        yield from sentence()                        # all of it read while the first command waits for its app
        gate.set()
        yield from sentence(0, 3)

    reports = list(listen(source(), Sentences("abrí notas", "abrí mapas"), lc, "es"))

    assert [r.transcript for r in reports] == ["abrí notas", "abrí mapas"]
    assert [[a["line"] for a in r.actions] for r in reports] == [[NOTES], [MAPS]] and ex.ran == [NOTES, MAPS]


def a_long_command(lc):
    """A finish that is a long phase (a cloud plan) until it is told to stop."""
    def finish(text, lang, t_end=None):
        with lc.long_running.held():
            wait_until(lc.ex.stop.is_set, timeout=3.0)
        return live_mod.LiveReport(lang=lang, transcript=text, finished=True)
    return finish


def test_a_stop_said_during_a_long_phase_stops_the_command_and_is_not_heard_as_a_command():
    lc, _, _ = opening({})
    lc.finish = a_long_command(lc)
    backend = Sentences("jugá una partida", "pará")

    def source():
        yield from sentence()
        wait_until(lc.long_running.is_set)
        yield from sentence()
        yield from sentence(0, 3)

    reports = list(listen(source(), backend, lc, "es"))

    assert [r.transcript for r in reports] == ["jugá una partida"]
    assert lc.ex.stop.is_set() and backend.streams == 2       # a new stream heard the stop, and nothing after it


def test_a_stop_said_outside_a_long_phase_is_not_decoded_during_the_command_and_is_heard_after_it():
    gate = threading.Event()
    lc, ex, _ = make({"abrí notas": [(0, "open", READY, NOTES, "abrí notas")]}, gate=gate)
    lc.speech_started = lambda: None
    backend = Sentences("abrí notas", "pará")

    def source():
        yield from sentence()
        yield from sentence()
        gate.set()
        yield from sentence(0, 3)

    heard = listen(source(), backend, lc, "es")
    first = next(heard)
    streams_during_the_command = backend.streams
    rest = list(heard)

    assert first.transcript == "abrí notas" and streams_during_the_command == 1
    assert [r.transcript for r in rest] == ["pará"] and backend.streams == 2


def test_in_hold_mode_a_stop_said_without_the_key_does_not_stop_a_long_phase():
    lc, _, _ = opening({})
    lc.finish = a_long_command(lc)
    phase_started = []

    def source():
        yield from sentence()
        phase_started.append(1)
        yield from sentence(0, 1)                     # letting the key go closes the first sentence
        wait_until(lc.long_running.is_set)
        yield from sentence()
        lc.ex.stop.set()                              # a double Escape ends it instead

    class KeyDownForTheFirstSentence:
        mode, cancelled = "hold", False

        @property
        def open(self):
            return not phase_started

        def text(self, text, lang):
            return text

    backend = Sentences("jugá una partida", "pará")
    reports = list(listen(source(), backend, lc, "es", activation=KeyDownForTheFirstSentence()))

    assert [r.transcript for r in reports] == ["jugá una partida"] and backend.streams == 1


def test_the_cloud_plan_is_a_long_phase_and_nothing_else_of_the_command_is(monkeypatch):
    lc, session, cloud = with_cloud([], [action("press #4")])
    phases = []
    original = cloud.handle
    cloud.handle = lambda *a, **k: phases.append(lc.long_running.is_set()) or original(*a, **k)
    local = session.handle
    session.handle = lambda *a, **k: phases.append(lc.long_running.is_set()) or local(*a, **k)

    lc.finish("add the cheapest to the cart", "en")

    assert phases == [False, True] and not lc.long_running.is_set()


# ------------------------------------------------------------------ until I tell you to stop
class StepRouter(FakeRouter):
    def parse(self, text, lang, final=False, quiet_ms=0.0, site=None):
        return list(self.table.get(text, []))


class StoppedAfter(FakeExecutor):
    """Stops the command (as a spoken stop does) once it has run `runs` lines."""

    def __init__(self, runs, **kw):
        super().__init__(**kw)
        self.runs = runs

    def run(self, action, snap, lang, wait=True):
        result = super().run(action, snap, lang, wait)
        if len(self.ran) == self.runs:
            self.stop.set()
        return result


SCROLLING = "bajá sin parar"


def scrolling(ex, monkeypatch, longest_s=300.0):
    monkeypatch.setattr(live_mod, "config", lambda: {"soft_close_ms": 160, "scroll_search_pages": 0,
                                                     "repeat": {"interval_s": 0.01, "longest_s": longest_s}})
    router = StepRouter({SCROLLING: [Step(0, "scroll", READY, "scroll down", "bajá", repeat=True)]})
    events = []
    lc = LiveCommand(FakeSession(), ex, router=router, log=lambda *_: None,
                     on_event=lambda kind, data: events.append((kind, data)))
    return lc, events


def test_a_repeating_scroll_runs_until_the_stop_flag_is_set_while_the_command_is_a_long_phase(monkeypatch):
    ex = StoppedAfter(4)
    lc, _ = scrolling(ex, monkeypatch)
    phases = []
    original = ex.run
    ex.run = lambda *a, **k: phases.append(lc.long_running.is_set()) or original(*a, **k)

    lc.finish(SCROLLING, "es")

    assert ex.ran == ["scroll down"] * 4 and all(phases) and not lc.long_running.is_set()


def test_the_report_of_a_stopped_repetition_keeps_the_first_run_and_says_it_was_told_to_stop(monkeypatch):
    lc, events = scrolling(StoppedAfter(4), monkeypatch)

    rep = lc.finish(SCROLLING, "es")

    assert [(a["line"], a["status"], a["detail"]) for a in rep.actions] == [
        ("scroll down", DONE, "repeating until told to stop"),
        ("scroll down", "stopped", "3 more times, until told to stop")]
    assert rep.error == "" and not rep.refused
    told = [data for kind, data in events if kind == "action"]
    assert [(data["status"], data.get("count")) for data in told] == [(DONE, None), ("stopped", 4)]


def test_a_repetition_ends_at_the_longest_it_may_run(monkeypatch):
    lc, _ = scrolling(FakeExecutor(), monkeypatch, longest_s=0.05)

    rep = lc.finish(SCROLLING, "es")

    assert rep.actions[-1]["status"] == DONE and "longest" in rep.actions[-1]["detail"]


def test_a_refused_run_ends_the_repetition_and_the_command(monkeypatch):
    ex = FakeExecutor()
    original = ex.run
    ex.run = lambda action, *a, **k: Result(REFUSED, "scroll down") if len(ex.ran) == 2 else original(action, *a, **k)
    lc, _ = scrolling(ex, monkeypatch)

    rep = lc.finish(SCROLLING, "es")

    assert rep.refused and rep.actions[-1]["status"] == REFUSED and len(ex.ran) == 2


def test_a_repetition_never_starts_before_the_sentence_has_ended(monkeypatch):
    ex = StoppedAfter(2)
    lc, _ = scrolling(ex, monkeypatch)

    lc.update(SCROLLING, "es", quiet_ms=500)
    lc.update(SCROLLING, "es", quiet_ms=500)
    lc.q.join()

    assert ex.ran == []


def test_unknown_front_prevents_a_lesson(monkeypatch) -> None:
    monkeypatch.setenv("FREEFALL_LESSONS", "1")
    command, _, _ = make({})

    assert command.finish("", "en").private
