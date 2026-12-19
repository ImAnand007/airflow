import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import replace

import pytest

from runtime import live as live_mod
from runtime.actions import Action, parse_line
from runtime.axtree import Snapshot
from runtime.draft import Draft, Drafter
from runtime.fast import BRAIN
from runtime.live import LiveCommand
from runtime.planner import Call
from runtime.revision import DRAFT_CLAUSE
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession
from tests.support.local_draft_fakes import SNAP, WINDOW_NUMBER, arm

TEXT = "copy the title and paste it in a new note"


class TextBrain:
    cloud = True
    sees_content = True

    def __init__(self, lines: tuple[str, ...] = ("done",), waiting: threading.Event | None = None,
                 resume: threading.Event | None = None, closed: threading.Event | None = None) -> None:
        self.lines, self.waiting, self.resume, self.closed = lines, waiting, resume, closed
        self.calls: list[tuple] = []
        self.pictures: list[object] = []
        self.last = Call(provider="fake", model="fake", ms_first_line=10.0)

    def plan(self, lang: str, transcript: str, snap: object, history: list,
             notes: list | None = None, picture: object = None) -> Iterator[Action]:
        self.calls.append((lang, transcript, snap, tuple(history), list(notes or [])))
        self.pictures.append(picture)
        try:
            for index, line in enumerate(self.lines):
                if index == 1 and self.waiting is not None:
                    assert self.resume is not None
                    self.waiting.set()
                    assert self.resume.wait(2)

                yield parse_line(line)
        finally:
            if self.closed is not None:
                self.closed.set()


class GatedDrafter(Drafter):
    def __init__(self) -> None:
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()
        self.held: Draft | None = None

    def _stream(self, draft: Draft, generator: Iterator[Action]) -> None:
        while draft.should_stream():
            if self.held is None:
                self.held = draft
                self.started.set()
                self.release.wait(2)
            action = self._next_line(generator)
            if action is None or not draft.add(action):
                break
            if action.verb == "done":
                break
        draft.finish()


def wait_until(predicate: Callable[[], bool], timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True

        time.sleep(0.005)

    return predicate()


def text_command(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest,
                 brain: TextBrain | None = None) -> tuple[LiveCommand, TextBrain, FakeSession]:
    monkeypatch.setenv("FREEFALL_LOOK", "0")
    draft = {"enabled": True, "sight": False, "quiet_ms": 120, "max_calls": 3}
    monkeypatch.setattr(live_mod, "config", lambda: {"soft_close_ms": 160, "min_word_confidence": 0.85,
                                                     "scroll_search_pages": 0, "draft": draft})
    router = FakeRouter({TEXT: [(0, "task", BRAIN, None, TEXT)]})
    router.tasks = True
    router.task_like = lambda *a: True
    executor = FakeExecutor()
    local, cloud = FakeSession(), FakeSession()
    brain = brain or TextBrain()
    cloud.brain = brain
    lc = LiveCommand(local, executor, router=router, log=lambda *_: None, cloud=cloud, decide=lambda note: None)
    lc.drafter = GatedDrafter()
    arm(lc)
    request.addfinalizer(lc.close)
    return lc, brain, cloud


def start_text_draft(lc: LiveCommand) -> Draft:
    lc.update(TEXT, "en", quiet_ms=120)
    drafter = lc.drafter
    assert isinstance(drafter, GatedDrafter) and drafter.started.wait(2)
    draft = drafter.current
    assert draft is not None

    return draft


def release_draft(lc: LiveCommand) -> None:
    drafter = lc.drafter
    assert isinstance(drafter, GatedDrafter)
    drafter.release.set()


class _ChangedWatch:
    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.alive = True

    def has_reported(self, mark: int) -> bool:
        return mark > 0

    def changed_since(self, mark: int) -> bool:
        return True


def test_a_valid_text_draft_reaches_the_planner_once_on_its_pre_read_snapshot(
        monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    lc, brain, cloud = text_command(monkeypatch, request)
    draft = start_text_draft(lc)

    release_draft(lc)
    assert wait_until(lambda: draft.is_closed)
    rep = lc.finish(TEXT, "en")

    assert brain.calls == [("en", TEXT, SNAP, (), [])]
    assert brain.pictures == [None] and lc.picture_request.budget.taken == 0
    assert cloud.planned == [(SNAP, ["done"])] and lc.draft_used is True
    assert [action["line"] for action in rep.actions] == ["done"]


@pytest.mark.parametrize("change", ["other_window", "other_app", "changed_watch", "action", "stop", "revision",
                                    "snapshot"])
def test_a_text_draft_cannot_reach_the_planner_after_its_read_stops_standing(
        monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, change: str) -> None:
    lc, brain, _ = text_command(monkeypatch, request)
    draft = start_text_draft(lc)

    if change == "other_window":
        lc.session.reader.number = WINDOW_NUMBER + 1
    elif change == "other_app":
        lc.session.reader.app["pid"] = 2
    elif change == "changed_watch":
        lc.pre_read = replace(lc.pre_read, watch=_ChangedWatch(lc.pre_read.watch.pid))
    elif change == "action":
        lc.pre_read = replace(lc.pre_read, actions_before=lc.pre_read.actions_before + 1)
    elif change == "stop":
        lc.ex.stop.set()
    elif change == "revision":
        lc.revision.change(DRAFT_CLAUSE)
    else:
        lc.pre_snap = Snapshot(app=dict(SNAP.app), window="Other", binding=SNAP.binding, elements=[])

    release_draft(lc)
    assert wait_until(lambda: draft.is_closed)
    assert brain.calls == []


@pytest.mark.parametrize("change", ["replaced", "dropped"])
def test_a_text_draft_cannot_reach_the_planner_after_its_owner_changes(
        monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, change: str) -> None:
    lc, brain, _ = text_command(monkeypatch, request)
    draft = start_text_draft(lc)

    if change == "replaced":
        assert lc.drafter.ask("open a different task", "en", SNAP, lambda: iter(()), owner=object())
    else:
        lc.drafter.drop()
    assert draft.is_abandoned

    release_draft(lc)
    assert wait_until(lambda: draft.is_closed)
    assert brain.calls == []


def test_cancelling_a_text_draft_while_the_planner_streams_still_closes_it(
        monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    waiting, resume, closed = threading.Event(), threading.Event(), threading.Event()
    brain = TextBrain(("press #1", "press #2"), waiting=waiting, resume=resume, closed=closed)
    lc, _, _ = text_command(monkeypatch, request, brain)

    draft = start_text_draft(lc)
    release_draft(lc)
    assert waiting.wait(2)

    lc.drafter.drop()
    resume.set()

    assert wait_until(lambda: draft.is_closed)
    assert closed.is_set() and draft.is_abandoned
