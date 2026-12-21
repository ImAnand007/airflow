from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from runtime import preferences
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import STOPPED, Executor
from runtime.safety import AllowAll

APP = {"name": "App", "bundle_id": "com.example.app", "pid": 7}
BUTTON_FRAME = [100.0, 100.0, 600.0, 400.0]
ROW_FRAME = [100.0, 100.0, 300.0, 20.0]


class FakeAS:
    def __init__(self) -> None:
        self.performed: list[tuple[str, str]] = []

    def AXUIElementPerformAction(self, handle: str, action: str) -> int:
        self.performed.append((handle, action))
        return 0

    def AXUIElementCopyActionNames(self, handle: str, _: object) -> tuple[int, list[str]]:
        return 0, []


class FakeAX:
    def __init__(self, nodes: dict[str, dict[str, object]]) -> None:
        self.nodes = nodes
        self.AS = FakeAS()
        self.sets: list[tuple[str, str, object]] = []
        self.hit: object = None

    def attrs(self, handle: str, names: list[str]) -> dict[str, object]:
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def attr(self, handle: str, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attr_raw(self, handle: str, name: str) -> object:
        return self.attr(handle, name)

    def set_attr(self, handle: str, name: str, value: object) -> int:
        self.sets.append((handle, name, value))
        if name == "AXFocused":
            return -25200
        return 0

    def element_at(self, pid: int, x: float, y: float) -> object:
        return self.hit

    def app_element(self, pid: int) -> str:
        return f"app{pid}"


class FakeReader:
    def __init__(self, nodes: dict[str, dict[str, object]]) -> None:
        self.ax = FakeAX(nodes)

    def front(self) -> dict[str, object]:
        return dict(APP)


class RecordingInput:
    def __init__(self, returns: bool, on_click: Callable[[], None] | None = None) -> None:
        self.returns = returns
        self.on_click = on_click
        self.clicks: list[tuple[float, float, int, str, float, Callable[[], bool] | None]] = []
        self.glides: list[tuple[float, float, int, Callable[[], bool] | None]] = []

    def click(self, x: float, y: float, count: int = 1, should_stop: Callable[[], bool] | None = None,
              button: str = "left", settle_s: float = 0.04) -> bool:
        self.clicks.append((x, y, count, button, settle_s, should_stop))
        if self.on_click is not None:
            self.on_click()
        return self.returns

    def glide_to(self, x: float, y: float, ms: int = 180,
                 should_stop: Callable[[], bool] | None = None) -> bool:
        self.glides.append((x, y, ms, should_stop))
        return should_stop is None or not should_stop()


@pytest.fixture(autouse=True)
def isolated_state() -> Iterator[None]:
    command_target.clear()
    preferences.reset()
    try:
        yield
    finally:
        command_target.clear()
        preferences.reset()


def button() -> tuple[Element, dict[str, dict[str, object]]]:
    element = Element(id=1, role="AXButton", kind="button", label="Archivo", frame=BUTTON_FRAME, handle="b")
    nodes = {"b": {"AXRole": "AXButton", "AXTitle": "Archivo", "AXFrame": BUTTON_FRAME, "AXEnabled": True}}
    return element, nodes


def row() -> tuple[Element, dict[str, dict[str, object]]]:
    element = Element(id=1, role="AXRow", kind="row", label="dos.txt", frame=list(ROW_FRAME), handle="row")
    nodes = {"row": {"AXRole": "AXRow", "AXTitle": "dos.txt", "AXFrame": ROW_FRAME, "AXEnabled": True}}
    return element, nodes


def snapshot(*elements: Element) -> Snapshot:
    return Snapshot(app=dict(APP), elements=list(elements))


def executor_for(reader: FakeReader, recording: RecordingInput) -> Executor:
    executor = Executor(reader, AllowAll(), dry_run=True, input_device=recording)
    executor.dry_run = False
    return executor


def test_a_point_click_stopped_without_a_stop_flag_reports_stopped() -> None:
    element, nodes = button()
    recording = RecordingInput(returns=False)
    executor = executor_for(FakeReader(nodes), recording)

    result = executor._do_point(parse_line("press #1 300 200"), element, snapshot(element), None)

    assert result.status == STOPPED
    assert executor.stop.is_set() is False
    assert len(recording.clicks) == 1 and recording.clicks[0][2] == 1
    should_stop = recording.clicks[0][5]
    assert callable(should_stop) and should_stop() is False


def test_a_row_double_click_cancelled_through_its_callback_reports_stopped() -> None:
    element, nodes = row()
    recording = RecordingInput(returns=True)
    executor = executor_for(FakeReader(nodes), recording)
    recording.on_click = executor.stop.set

    result = executor._do_open(parse_line("open #1"), element, snapshot(element), None)

    assert result.status == STOPPED
    assert executor.stop.is_set() is True
    assert len(recording.clicks) == 1 and recording.clicks[0][2] == 2
    should_stop = recording.clicks[0][5]
    assert callable(should_stop) and should_stop() is True


def test_a_focus_fallback_click_stopped_without_a_stop_flag_reports_stopped() -> None:
    element, nodes = button()
    reader = FakeReader(nodes)
    recording = RecordingInput(returns=False)
    executor = executor_for(reader, recording)

    _, result = executor._focus(parse_line("focus #1"), element, snapshot(element), None, check_secure=False)

    assert result is not None and result.status == STOPPED
    assert reader.ax.sets == [("b", "AXFocused", True)]
    assert executor.stop.is_set() is False
    assert len(recording.clicks) == 1 and recording.clicks[0][2] == 1
    should_stop = recording.clicks[0][5]
    assert callable(should_stop) and should_stop() is False
