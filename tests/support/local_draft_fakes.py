"""Fakes shared by the local draft tests: one screen read, a selector, a trigger and a watch."""
import threading

from runtime import axtree, live as live_mod
from runtime import localdraft
from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.executor import DONE, FAILED
from runtime.live import LiveCommand

from tests.commands.test_live import FakeExecutor, FakeRouter, FakeSession

NOTES = 'open_app "Notes"'
SNAP = Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes", "pid": 1}, window="Notes",
                binding=Binding("Notes"),
                elements=[Element(id=i, role="AXButton", kind="button", label=f"b{i}") for i in range(1, 7)])
SPARSE = Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes", "pid": 1},
                  window="Notes", binding=Binding("Notes"),
                  elements=[Element(id=2, role="AXButton", kind="button", label="b2")])

FRONT = {"bundle_id": "com.apple.Notes", "name": "Notes", "pid": 1}
WINDOW_NUMBER = 100


class Selector:
    """A local selector whose answer, and the thread each question came from, are recorded."""

    def __init__(self, lines=("press #2",), wait=False):
        self.lines, self.wait = list(lines), wait
        self.asked, self.threads = [], []
        self.min_confidence = 0.0
        self.last = None

    def plan(self, lang, transcript, snap, history):
        self.record(transcript, snap, history)
        yield from self.answer()

    def record(self, transcript, snap, history):
        self.asked.append((transcript, snap, list(history)))
        self.threads.append(threading.get_ident())

    def answer(self):
        if self.wait:
            yield Action("wait")
            return
        for line in self.lines:
            yield parse_line(line)


class Trigger:
    def __init__(self, act=True):
        self.act = act
        self.asked = []

    def act_now(self, text, lang, threshold=0.8):
        self.asked.append(text)
        return self.act


class Watch:
    """An app's notifications: `changed` is whether anything arrived since the mark, `alive`
    whether the watch still follows the app, `pid` the app it follows."""

    def __init__(self, changed=False, alive=True, pid=1):
        self.changed, self.alive, self.pid = changed, alive, pid

    def changed_since(self, mark):
        return self.changed

    def has_reported(self, mark):
        return self.alive and mark > 0


class Ax:
    def __init__(self, screen):
        self.screen = screen

    def app_element(self, pid):
        return ("app", pid)

    def attr_raw(self, element, name):
        if name in ("AXFocusedWindow", "AXMainWindow"):
            return self.screen.window
        if name == "AXWindowNumber":
            return self.screen.number
        return None

    def attr(self, element, name):
        return self.screen.number if name == "AXWindowNumber" else None


class Screen:
    """A reader whose front app, focused window and window number a test can move under a draft."""

    def __init__(self, app=None, window="Notes", number=WINDOW_NUMBER):
        self.app = dict(app or FRONT)
        self.window = window
        self.number = number
        self.ax = Ax(self)

    def front(self):
        return self.app

    def pump(self, seconds):
        pass


class DraftSession(FakeSession):
    """A session that also keeps the snapshot each clause was handed as its first read."""

    def __init__(self):
        super().__init__()
        self.first_snaps = []

    def handle(self, transcript, lang, *args, **kwargs):
        self.first_snaps.append(kwargs.get("first_snap"))
        report = super().handle(transcript, lang, *args, **kwargs)
        for action in report.actions:
            action["drafted"] = kwargs.get("first_plan") is not None
        return report


class Replanned(DraftSession):
    """A session whose drafted first line failed: it plans the clause again and runs `then`."""

    def __init__(self, then="press #9"):
        super().__init__()
        self.then = then

    def handle(self, transcript, lang, *args, **kwargs):
        plan = kwargs.get("first_plan")
        if plan is None:
            return super().handle(transcript, lang, *args, **kwargs)

        planned = [action.line() for action in plan]
        self.first_snaps.append(kwargs.get("first_snap"))
        self.planned.append((kwargs.get("first_snap"), planned))
        from runtime.session import Report
        report = Report(lang=lang, transcript=transcript)
        report.actions = [{"line": planned[0], "status": FAILED, "detail": "", "fallback": None, "risk": None,
                           "ms": 1.0, "t": 5.0, "drafted": True},
                          {"line": self.then, "status": DONE, "detail": "", "fallback": None, "risk": None,
                           "ms": 1.0, "t": 6.0}]
        return report


class Expanded(DraftSession):
    """A session that ran the drafted line after expanding its text, as Session.handle does for a
    dictated `type`."""

    def __init__(self, line):
        super().__init__()
        self.line = line

    def handle(self, transcript, lang, *args, **kwargs):
        plan = kwargs.get("first_plan")
        if plan is None:
            return super().handle(transcript, lang, *args, **kwargs)

        self.first_snaps.append(kwargs.get("first_snap"))
        self.planned.append((kwargs.get("first_snap"), [action.line() for action in plan]))
        from runtime.session import Report
        report = Report(lang=lang, transcript=transcript)
        report.actions = [{"line": self.line, "status": DONE, "detail": "", "fallback": None, "risk": None,
                           "ms": 1.0, "t": 5.0, "drafted": True}]
        return report


def install_screen(monkeypatch):
    """Make every read of the screen give the same small window, with the draft setting on."""
    draft = {"enabled": False, "sight": False, "quiet_ms": 120, "max_calls": 3, "local": True, "local_most": 2}
    monkeypatch.setattr(live_mod, "config", lambda: {"soft_close_ms": 160, "min_word_confidence": 0.85,
                                                     "scroll_search_pages": 0, "draft": draft})
    monkeypatch.setattr(axtree, "capture", lambda *a, **k: SNAP)
    from runtime import vision
    monkeypatch.setattr(vision, "point_at", lambda *a, **k: None)


def arm(lc, snap=None):
    """Everything a local draft needs: the read taken when speech began, a live watch on the app in
    front, and the window it was read in. Returns the watch a test may move under the draft."""
    snap = SNAP if snap is None else snap
    lc.session.reader = Screen(dict(snap.app))
    watch = Watch(pid=int((snap.app or {}).get("pid") or 1))
    heard = (watch, 1)
    lc.pre_snap = snap
    lc.pre_heard = (heard, axtree.actions_count())
    window = (lc.session.reader.window, lc.session.reader.number)
    lc.pre_read = localdraft.record(snap, heard, lc.pre_heard[1], (window, window))
    return watch


def make(table, selector=None, trigger=None, cloud=None, **executor_options):
    ex = FakeExecutor(**executor_options)
    session = DraftSession()
    session.brain = selector or Selector()
    lc = LiveCommand(session, ex, router=FakeRouter(table), log=lambda *_: None, trigger=trigger or Trigger(),
                     cloud=cloud, decide=lambda note: None)
    arm(lc)
    return lc, ex, session


def speak(lc, text, times=2, lang="en"):
    """Two fresh decodes that agree, with the last word still unsure: `_fire` does not act on it,
    so the draft is what decides. Wait for every question the draft settings let through, so the
    checks that follow see settled drafts; when none is asked it returns at once."""
    for _ in range(times):
        lc.update(text, lang, last_conf=0.5)
    assert lc.local_drafts.settle()
