from __future__ import annotations

from types import SimpleNamespace

import pytest

from runtime import preferences
from runtime.guide import gate
from runtime.realtime.build import _adopt_saved_mode, _task_runner
from runtime.session_types import Report
from runtime.stopflag import StopFlag
from tests.support.live_fakes import FakeExecutor

SETTINGS = "settings.json"


class FakeCloud:
    """A planner that records the work it was handed and answers with a fixed report."""

    def __init__(self, report: Report) -> None:
        self.report = report
        self.calls: list[tuple[str, str]] = []

    def handle(self, text: str, lang: str) -> Report:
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
        self.events: list[tuple[str, dict]] = []

    def _emit(self, kind: str, data: dict) -> None:
        self.events.append((kind, data))


def saved_mode(tmp_path, mode: str) -> None:
    preferences.save(preferences.Preferences(mode=mode), str(tmp_path / SETTINGS))


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


def test_adopting_the_saved_mode_reports_whether_guide_mode_is_on(tmp_path) -> None:
    parts = FakeParts(gate.wrap(FakeExecutor()))

    saved_mode(tmp_path, "guide")
    assert _adopt_saved_mode(parts) is True

    saved_mode(tmp_path, "act")
    assert _adopt_saved_mode(parts) is False


def test_a_delegated_task_runs_on_the_cloud_planner() -> None:
    cloud = FakeCloud(Report(lang="en", transcript="book a table", answer="the table is booked"))
    session = FakeCloud(Report(lang="en", transcript="book a table"))
    parts = FakeParts(gate.wrap(FakeExecutor()), cloud=cloud, session=session)

    task = _task_runner(parts)

    assert task.start("book a table") == "working"
    assert task.wait(2.0)
    assert task.status() == "done: the table is booked"
    assert cloud.calls == [("book a table", "en")]
    assert session.calls == []


def test_a_delegated_task_without_a_cloud_planner_fails() -> None:
    from runtime.ownplanner import NEEDS_PLANNER

    parts = FakeParts(gate.wrap(FakeExecutor()), cloud=None)

    task = _task_runner(parts)
    task.start("book a table")

    assert task.wait(2.0)
    assert task.status() == f"failed: {NEEDS_PLANNER}"
