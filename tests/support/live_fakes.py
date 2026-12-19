import time

import pytest

from runtime import axtree, live as live_mod
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, Result
from runtime.fast import Step
from runtime.live import LiveCommand
from runtime.safety import StopFlag
from runtime.session import Report


class FakeReader:
    def front(self):
        return {"name": "Notes", "path": "/Applications/Notes.app"}

    def pump(self, seconds):
        time.sleep(min(seconds, 0.01))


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


def action(line, status=DONE):
    return {"line": line, "status": status, "detail": "", "fallback": None, "risk": None, "ms": 1.0, "t": 5.0}


class Cloud(FakeSession):
    pass


class FinishedCloud(Cloud):
    """A cloud planner that looked again after its steps and said there is nothing left to do."""

    def handle(self, *a, **kw):
        rep = super().handle(*a, **kw)
        rep.finished = True
        return rep
