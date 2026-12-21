from __future__ import annotations

import pytest

from runtime import live as live_mod
from runtime import preferences
from runtime.actions import parse_line
from runtime.fast import BRAIN
from runtime.live import LiveCommand
from runtime.planner import Call
from runtime.recall import store
from runtime.recall.context import FENCE_TAG
from runtime.recall.schema import fact_for, global_scope
from runtime.session import Session
from tests.support.live_fakes import FakeExecutor, FakeRouter
from tests.support.local_draft_fakes import SNAP, DraftSession, Screen, Selector, arm, install_screen, make, speak
from tests.support.waiting import wait_until

TEXT = "use my saved project color"
VALUE = "maple"


class RecallBrain:
    cloud = True
    sees_content = True

    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.last = Call()

    def plan(self, lang, transcript, snap, history, notes=None):
        self.calls.append(list(notes or []))
        self.last = Call(provider="fake", model="fake")
        yield parse_line("done")


class CloudSession(Session):
    def __init__(self, brain, executor) -> None:
        super().__init__(brain, executor, Screen(), max_rounds=2, log=lambda *_: None, watch_factory=lambda: None)

    def _read_front(self, heard):
        return SNAP

    def _window_only(self):
        return SNAP

    def _where(self, snapshot, cloud, front=None) -> str:
        return ""

    def _write(self, report) -> None:
        return None


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


@pytest.fixture(autouse=True)
def screen(monkeypatch):
    install_screen(monkeypatch)


def save_fact(tmp_path, monkeypatch) -> None:
    path = tmp_path / "recall.json"
    store.save((fact_for(global_scope(), "project color", VALUE),), str(path))
    monkeypatch.setenv("FREEFALL_RECALL", str(path))


def cloud_command(monkeypatch, text: str = TEXT) -> tuple[LiveCommand, RecallBrain]:
    config = {"soft_close_ms": 160, "min_word_confidence": 0.85, "scroll_search_pages": 0,
              "draft": {"enabled": True, "quiet_ms": 120, "max_calls": 3}}
    monkeypatch.setattr(live_mod, "config", lambda: config)
    brain = RecallBrain()
    router = FakeRouter({text: [(0, "task", BRAIN, None, text)]})
    router.tasks = True
    router.task_like = lambda *args: True
    cloud = CloudSession(brain, FakeExecutor())
    command = LiveCommand(DraftSession(), FakeExecutor(), router=router, log=lambda *_: None,
                          cloud=cloud, decide=lambda note: None)
    arm(command)
    return command, brain


def test_final_saved_fact_marker_bypasses_the_speculative_cloud_draft(tmp_path, monkeypatch) -> None:
    save_fact(tmp_path, monkeypatch)
    lc, brain = cloud_command(monkeypatch)
    try:
        speak(lc, TEXT)
        assert wait_until(lambda: len(brain.calls) == 1)
        assert VALUE not in "\n".join(brain.calls[0])

        lc.finish(TEXT, "en")

        notes = ["\n".join(call) for call in brain.calls]
        assert len(notes) >= 2
        assert VALUE not in notes[0]
        assert any(VALUE in note and f"<{FENCE_TAG}>" in note for note in notes[1:])
        assert lc.draft_used is False
        assert lc.last_run is None
        assert lc.recent.use("none", lc.pre_snap, planner=brain).should_attach is False
        assert lc._routines.finished is None
    finally:
        lc.close()


def test_final_saved_fact_marker_bypasses_the_local_speculative_draft() -> None:
    selector = Selector(["press #2"])
    lc, _, session = make({TEXT: [(0, "other", BRAIN, None, TEXT)]}, selector=selector)
    try:
        speak(lc, TEXT)
        assert len(selector.asked) == 1

        rep = lc.finish(TEXT, "en")

        assert session.planned == []
        assert session.calls == [(TEXT, [])]
        assert rep.local_drafted is False
    finally:
        lc.close()
