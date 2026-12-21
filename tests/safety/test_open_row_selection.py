from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence

import pytest

from runtime import keys, preferences
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, STALE, STOPPED, Executor
from runtime.safety import AllowAll, Risk

APP = {"name": "Finder", "bundle_id": "com.apple.finder", "pid": 11,
       "path": "/System/Library/CoreServices/Finder.app"}


class FakeAX:
    def __init__(self, row: Element) -> None:
        self.row = row

    def attrs(self, handle: object, names: Sequence[str]) -> dict[str, object]:
        if handle != self.row.handle:
            return {}
        node = {"AXRole": self.row.role, "AXTitle": self.row.label, "AXFrame": self.row.frame, "AXEnabled": True}
        return {name: node[name] for name in names if name in node}


class FakeReader:
    def __init__(self, row: Element) -> None:
        self.row = row
        self.selected = False
        self.ax = FakeAX(row)

    def front(self) -> dict[str, object]:
        return dict(APP)

    def window(self, pid: int, limits: object) -> tuple[dict[str, object], dict[str, object]]:
        node = {"role": "AXRow", "title": self.row.label, "selected": self.selected, "_ax": self.row.handle}
        return {"title": "", "tree": {"role": "AXWindow", "title": "", "children": [node]}}, {}

    def set_app_flag(self, pid: int, flag: str, value: bool) -> None:
        return None


class MovingInput:
    def __init__(self, moved: Callable[[], None], is_done: bool = True) -> None:
        self.moved = moved
        self.is_done = is_done
        self.glides: list[tuple[float, float, int]] = []
        self.clicks: list[tuple[float, float, int]] = []

    def glide_to(self, x: float, y: float, ms: int = 180,
                 should_stop: Callable[[], bool] | None = None) -> bool:
        self.glides.append((x, y, ms))
        self.moved()
        if not self.is_done:
            return False

        return should_stop is None or not should_stop()

    def click(self, x: float, y: float, count: int = 1, should_stop: Callable[[], bool] | None = None,
              button: str = "left", settle_s: float = 0.04) -> None:
        self.clicks.append((x, y, count))

    def pointer_position(self) -> tuple[float, float]:
        return (0.0, 0.0)


class RecordingConfirmer(AllowAll):
    def __init__(self) -> None:
        self.questions: list[Risk] = []

    def ask(self, question: str, risk: Risk, lang_code: str) -> bool:
        self.questions.append(risk)
        return True


@pytest.fixture(autouse=True)
def clean_state() -> Iterator[None]:
    preferences.reset()
    command_target.clear()
    try:
        yield
    finally:
        preferences.reset()
        command_target.clear()
        keys.acting_on(None)


def _row(label: str) -> Element:
    return Element(id=1, role="AXRow", kind="row", label=label,
                   frame=[100.0, 100.0, 300.0, 20.0], handle="row")


def _snapshot(row: Element) -> Snapshot:
    return Snapshot(app=dict(APP), elements=[row])


def test_native_row_open_with_risk_stops_when_selection_changes_during_motion() -> None:
    row = _row("Delete note")
    reader = FakeReader(row)
    moving = MovingInput(lambda: setattr(reader, "selected", True))
    confirmer = RecordingConfirmer()
    executor = Executor(reader, confirmer, input_device=moving)

    result = executor.run(parse_line("open #1"), _snapshot(row), "en")

    assert result.status == STALE and "selection" in result.detail
    assert [risk.kind for risk in confirmer.questions] == ["delete"]
    assert moving.glides and moving.clicks == []


def test_native_row_open_without_risk_keeps_double_clicking_when_selection_changes() -> None:
    row = _row("Report.pdf")
    reader = FakeReader(row)
    moving = MovingInput(lambda: setattr(reader, "selected", True))
    executor = Executor(reader, AllowAll(), input_device=moving)

    result = executor.run(parse_line("open #1"), _snapshot(row), "en")

    assert result.status == DONE
    assert moving.glides and moving.clicks == [(170.0, 110.0, 2)]


def test_native_row_open_stops_when_the_glide_returns_false() -> None:
    row = _row("Report.pdf")
    reader = FakeReader(row)
    moving = MovingInput(lambda: None, is_done=False)
    executor = Executor(reader, AllowAll(), input_device=moving)

    result = executor.run(parse_line("open #1"), _snapshot(row), "en")

    assert result.status == STOPPED
    assert moving.clicks == []
