from __future__ import annotations

from types import SimpleNamespace

import pytest

from runtime import preferences
from runtime.actions import parse_line
from runtime.executor import DONE, FAILED
from runtime.guide import gate
from runtime.guide.schema import GuideDecision
from runtime.realtime.build import _adopt_saved_mode, _mark, _run, _task_runner
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot
from runtime.stopflag import StopFlag
from tests.support.live_fakes import FakeExecutor

SETTINGS = "settings.json"


class FakeCloud:
    """A planner that records the work it was handed and answers with a fixed report."""

    def __init__(self, report: Report) -> None:
        self.report = report
        self.calls: list[tuple[str, str]] = []

    def handle(self, text: str, lang: str, *, max_rounds: object = None) -> Report:
        self.calls.append((text, lang))
        return self.report


class FakeParts:
    """A running service, with nothing on the Mac behind it."""

    def __init__(self, executor: FakeExecutor, cloud: FakeCloud | None = None,
                 session: FakeCloud | None = None) -> None:
        self.reader = object()
        self.live = SimpleNamespace(ex=executor, guide=gate.Guide(executor), cloud=cloud, session=session)
        self.default_lang = "en"
        self.stop_flag = StopFlag()
        self.audio_out = None
        self.warnings: list[str] = []
        self.task = None
        self.events: list[tuple[str, dict[str, str]]] = []

    def _emit(self, kind: str, data: dict[str, str]) -> None:
        self.events.append((kind, data))


def saved_mode(tmp_path, mode: str) -> None:
    preferences.save(preferences.Preferences(mode=mode), str(tmp_path / SETTINGS))


def screen() -> Snapshot:
    return Snapshot(app={"name": "Fake", "pid": 1},
                    elements=[Element(id=1, role="AXButton", kind="button", label="Go")])


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


def test_an_acting_tool_call_is_refused_when_guide_mode_is_saved_now(tmp_path) -> None:
    saved_mode(tmp_path, "act")
    raw = FakeExecutor()
    parts = FakeParts(gate.wrap(raw))
    run = _run(parts, screen)

    saved_mode(tmp_path, "guide")
    result = run(parse_line("press #1"))

    assert result.status == FAILED
    assert raw.ran == []


def test_an_acting_tool_call_runs_when_the_saved_mode_goes_back_to_act(tmp_path) -> None:
    saved_mode(tmp_path, "guide")
    raw = FakeExecutor()
    parts = FakeParts(gate.wrap(raw))
    run = _run(parts, screen)

    saved_mode(tmp_path, "act")
    result = run(parse_line("press #1"))

    assert result.status == DONE
    assert raw.ran == ["press #1"]


def test_adopting_the_saved_mode_reports_whether_guide_mode_is_on(tmp_path) -> None:
    parts = FakeParts(gate.wrap(FakeExecutor()))

    saved_mode(tmp_path, "guide")
    assert _adopt_saved_mode(parts) is True

    saved_mode(tmp_path, "act")
    assert _adopt_saved_mode(parts) is False


def test_a_delegated_task_runs_on_the_cloud_planner() -> None:
    cloud = FakeCloud(Report(lang="en", transcript="book a table", answer="the table is booked",
                             finished=True))
    session = FakeCloud(Report(lang="en", transcript="book a table", finished=True))
    parts = FakeParts(gate.wrap(FakeExecutor()), cloud=cloud, session=session)

    task = _task_runner(parts)

    assert task.start("book a table") == "working"
    assert task.wait(2.0)
    assert task.status() == "done"
    assert cloud.calls == [("book a table", "en")]
    assert session.calls == []


def test_a_delegated_task_without_a_cloud_planner_fails() -> None:
    from runtime.ownplanner import NEEDS_PLANNER

    parts = FakeParts(gate.wrap(FakeExecutor()), cloud=None)

    task = _task_runner(parts)
    task.start("book a table")

    assert task.wait(2.0)
    assert task.status() == f"failed: {NEEDS_PLANNER}"


def test_mark_refreshes_the_saved_mode_before_running(tmp_path) -> None:
    """mark must clear a spoken guide request when the saved mode is act."""
    raw = FakeExecutor()
    parts = FakeParts(gate.wrap(raw))
    mark = _mark(parts, screen)
    parts.live.guide.set("how do I change the wallpaper", "en")
    assert parts.live.guide.is_active() is True
    saved_mode(tmp_path, "act")

    mark(["draw circle #4"])

    assert parts.live.guide.is_active() is False
    assert raw.ran == ["draw circle #4"]


def test_mark_allows_annotations_when_guide_mode_is_saved(tmp_path) -> None:
    """mark still draws annotations while guide mode is saved."""
    raw = FakeExecutor()
    parts = FakeParts(gate.wrap(raw))
    mark = _mark(parts, screen)
    saved_mode(tmp_path, "guide")

    result = mark(["draw circle #4"])

    assert result is None
    assert raw.ran == ["draw circle #4"]


def test_a_delegated_task_refreshes_guide_mode_before_running(tmp_path) -> None:
    """Delegation refreshes the saved mode so the gate is current when the cloud acts."""
    raw = FakeExecutor()
    parts = FakeParts(gate.wrap(raw), cloud=FakeCloud(
        Report(lang="en", transcript="do it", answer="done", finished=True)))

    saved_mode(tmp_path, "guide")
    task = _task_runner(parts)

    task.start("do something")
    task.wait(2.0)

    assert parts.live.guide.is_active() is True
    assert parts.live.cloud.calls == []
