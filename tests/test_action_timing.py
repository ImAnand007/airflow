from __future__ import annotations

import time
from collections.abc import Iterator

import pytest

from runtime.actiontiming import extract_verb, first_effective_start, is_effective_action
from runtime.actions import Action, parse
from runtime.axtree import Snapshot
from runtime.fast import BRAIN, Step
from runtime.live import LiveCommand
from runtime.result import DONE, DRY, FAILED, NOOP, Result
from runtime.safety import StopFlag
from runtime.session import Report, Session


class FakeReader:
    def front(self) -> dict[str, str]:
        return {"name": "Notes", "bundle_id": "com.apple.Notes", "path": "/Applications/Notes.app"}

    def pump(self, seconds: float) -> None:
        pass


class LiveExecutor:
    def __init__(self) -> None:
        self.stop = StopFlag()
        self.dry_run = True
        self.browser = None
        self.last_opened = None
        self.ran: list[str] = []

    def run(self, action: Action, snap: Snapshot | None, lang: str, wait: bool = True) -> Result:
        self.ran.append(action.line())
        return Result(DONE, action.line())

    def wait_front(self, path: str, timeout: float = 4.0) -> bool:
        return True


class LiveRouter:
    def __init__(self, table: dict[str, list[tuple]]) -> None:
        self.table = table

    def parse(self, text: str, lang: str, final: bool = False, quiet_ms: float = 0.0,
              site: str | None = None) -> list[Step]:
        return [Step(*step) for step in self.table.get(text, [])]

    def language(self, text: str, code: str) -> str:
        return code

    def is_task(self, steps: list[Step], text: str, code: str) -> bool:
        return False

    def task_like(self, text: str, code: str) -> bool:
        return False


class LiveSession:
    def __init__(self, actions: list[dict[str, object]]) -> None:
        self.reader = FakeReader()
        self.brain = object()
        self.actions = actions
        self.calls: list[str] = []

    def handle(self, transcript: str, lang: str, t0: float | None = None, history: list[str] | None = None,
               first_snap: Snapshot | None = None, forbid: tuple = (), look: bool = False, permit=None,
               max_rounds: int | None = None, first_plan=None, sight: bool = False,
               first_picture=None) -> Report:
        self.calls.append(transcript)
        report = Report(lang=lang, transcript=transcript)
        report.actions = [dict(action) for action in self.actions]
        report.finished = True
        return report


class SessionBrain:
    cloud = False

    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.last = None
        self.calls: list[list[str]] = []

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str]) -> Iterator[Action]:
        self.calls.append(list(history))
        yield from parse(self.replies.pop(0) if self.replies else "done")


class SessionExecutor:
    def __init__(self, results: list[tuple[str, float]]) -> None:
        self.stop = StopFlag()
        self.dry_run = True
        self.results = list(results)
        self.ran: list[str] = []

    def run(self, action: Action, snap: Snapshot | None, lang: str, wait: bool = True) -> Result:
        self.ran.append(action.line())
        status, ms = self.results.pop(0)
        return Result(status, action.line(), ms=ms)


class SilentSession(Session):
    def _write(self, rep: Report) -> None:
        pass

    def _read_front(self, heard: object) -> Snapshot:
        return _snapshot()


def _snapshot() -> Snapshot:
    return Snapshot(app={"name": "X", "bundle_id": "x", "pid": 1})


def _live_action(line: str, status: str, t: float, ms: float) -> dict[str, object]:
    return {"line": line, "status": status, "detail": "", "risk": None, "ms": ms, "t": t}


def test_extract_verb_reads_only_the_leading_verb() -> None:
    assert extract_verb('type "open_app \\"Notes\\""') == "type"
    assert extract_verb("  press #1") == "press"
    assert extract_verb("") == ""


def test_is_effective_action_requires_done_effect_and_not_memory() -> None:
    assert is_effective_action(DONE, "press") is True
    assert is_effective_action(DONE, "draw") is False
    assert is_effective_action(DRY, "press") is False
    assert is_effective_action(DONE, "press", "memory") is False
    assert is_effective_action(DONE, "unknown") is False


@pytest.mark.parametrize("line", [
    "draw box #1",
    'note "x"',
    "erase",
    'confirm "ok"',
    "done",
    "wait",
    "read",
    "look",
    'answer "hi"',
    "long",
])
def test_first_effective_start_ignores_non_effect_verbs(line: str) -> None:
    actions = [{"line": line, "status": DONE, "source": "brain", "t": -10.0}]

    assert first_effective_start(actions) is None


def test_first_effective_start_keeps_negative_start_times() -> None:
    actions = [
        {"line": "press #1", "status": DONE, "source": "brain", "t": -120.0},
        {"line": "copy_page", "status": DONE, "source": "brain", "t": 50.0},
    ]

    assert first_effective_start(actions) == -120.0


@pytest.mark.parametrize("status", [FAILED, DRY, NOOP, "stale", "refused", "stopped", "skipped"])
def test_first_effective_start_requires_a_done_status(status: str) -> None:
    actions = [{"line": "press #1", "status": status, "source": "brain", "t": 10.0}]

    assert first_effective_start(actions) is None


def test_first_effective_start_ignores_memory_source() -> None:
    actions = [{"line": "press #1", "status": DONE, "source": "memory", "t": -50.0}]

    assert first_effective_start(actions) is None


def test_first_effective_start_ignores_malformed_entries() -> None:
    actions = [
        {"line": "press #1", "status": DONE, "source": "brain"},
        {"line": "press #1", "status": DONE, "source": "brain", "t": True},
        {"line": 3, "status": DONE, "source": "brain", "t": 5.0},
        {"status": DONE, "source": "brain", "t": 6.0},
        {"line": "press #1", "status": DONE, "source": "brain", "t": -7.0},
    ]

    assert first_effective_start(actions) == -7.0


def test_live_first_action_uses_effective_done_actions_and_keeps_ms_done() -> None:
    actions = [
        _live_action("draw box #1", DONE, -500.0, 100.0),
        _live_action('note "x"', DONE, -300.0, 500.0),
        _live_action("erase", DONE, -250.0, 50.0),
        _live_action('confirm "ok"', DONE, -200.0, 50.0),
        _live_action("done", DONE, -180.0, 10.0),
        _live_action("wait", DONE, -170.0, 10.0),
        _live_action("read", DONE, -160.0, 10.0),
        _live_action("look", DONE, -150.0, 10.0),
        _live_action('answer "hi"', DONE, -140.0, 10.0),
        _live_action("long", DONE, -130.0, 10.0),
        _live_action("press #1", FAILED, -400.0, 50.0),
        _live_action('type "hello"', DONE, -120.0, 200.0),
        _live_action("copy_page", DONE, 50.0, 40.0),
    ]
    command = LiveCommand(
        LiveSession(actions),
        LiveExecutor(),
        router=LiveRouter({"open notes": [(0, "other", BRAIN, None, "open notes")]}),
        log=lambda *_: None,
        decide=lambda note: None,
    )

    try:
        report = command.finish("open notes", "en", t_end=100.0)
    finally:
        command.close()

    assert [action["line"] for action in report.actions] == [action["line"] for action in actions]
    assert report.ms_first_action == -120.0
    assert report.ms_done == 200.0


def test_session_first_action_skips_overlay_and_no_effect_actions() -> None:
    brain = SessionBrain(['draw box #1\nnote "x"\nerase\nconfirm "ok"\ncopy_page'])
    executor = SessionExecutor([(DONE, 10.0), (DONE, 10.0), (DONE, 10.0), (NOOP, 10.0), (DONE, 25.0)])
    session = SilentSession(brain, executor, FakeReader(), log=lambda *_: None, watch_factory=lambda: None)
    t0 = time.perf_counter() + 5.0

    report = session.handle("open notes", "en", t0=t0, first_snap=_snapshot())

    assert [action["status"] for action in report.actions] == [DONE, DONE, DONE, NOOP, DONE]
    assert report.ms_to_first_action == pytest.approx(report.actions[-1]["t"])
    assert report.ms_to_first_action is not None and report.ms_to_first_action < 0


def test_session_first_action_requires_done_status() -> None:
    brain = SessionBrain(["copy_page\nselect all\ncopy"])
    executor = SessionExecutor([(DRY, 5.0), (NOOP, 5.0), (DONE, 15.0)])
    session = SilentSession(brain, executor, FakeReader(), log=lambda *_: None, watch_factory=lambda: None)
    t0 = time.perf_counter() + 5.0

    report = session.handle("open notes", "en", t0=t0, first_snap=_snapshot())

    assert [action["status"] for action in report.actions] == [DRY, NOOP, DONE]
    assert report.ms_to_first_action == pytest.approx(report.actions[-1]["t"])


def test_session_first_action_ignores_failed_attempt_and_counts_later_success() -> None:
    brain = SessionBrain(["copy_page", "select all"])
    executor = SessionExecutor([(FAILED, 5.0), (DONE, 15.0)])
    session = SilentSession(brain, executor, FakeReader(), log=lambda *_: None, watch_factory=lambda: None)
    t0 = time.perf_counter() + 5.0

    report = session.handle("open notes", "en", t0=t0, first_snap=_snapshot())

    assert [action["status"] for action in report.actions] == [FAILED, DONE]
    assert report.ms_to_first_action == pytest.approx(report.actions[-1]["t"])
    assert len(brain.calls) == 2
