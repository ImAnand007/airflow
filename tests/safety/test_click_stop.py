from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from runtime import target as command_target
from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import STOPPED, Executor, Result
from runtime.safety import AllowAll, StopFlag

APP = {"name": "App", "bundle_id": "com.example.app", "pid": 7}
FRAME = [100.0, 100.0, 600.0, 400.0]


class FakeAS:
    def __init__(self) -> None:
        self.actions: dict[object, list[str]] = {}
        self.performed: list[tuple[object, str]] = []

    def AXUIElementCopyActionNames(self, handle: object, _: object) -> tuple[int, list[str]]:
        return 0, list(self.actions.get(handle, []))

    def AXUIElementPerformAction(self, handle: object, name: str) -> int:
        self.performed.append((handle, name))
        return 0


class FakeAX:
    def __init__(self, nodes: dict[str, dict[str, object]]) -> None:
        self.nodes = nodes
        self.AS = FakeAS()
        self.sets: list[tuple[object, str, object]] = []
        self.hit: object = None

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
        node = self.nodes.get(str(handle), {})
        return {name: node[name] for name in names if name in node}

    def attr(self, handle: object, name: str) -> object:
        return self.nodes.get(str(handle), {}).get(name)

    def attr_raw(self, handle: object, name: str) -> object:
        return self.attr(handle, name)

    def set_attr(self, handle: object, name: str, value: object) -> int:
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
    def __init__(self) -> None:
        self.clicks: list[tuple[float, float, int, str]] = []

    def click(self, x: float, y: float, count: int = 1, should_stop: Callable[[], bool] | None = None,
              button: str = "left", settle_s: float = 0.04) -> bool:
        self.clicks.append((x, y, count, button))
        return True


class StopOnValidationExecutor(Executor):
    def __init__(self, reader: FakeReader, input_device: RecordingInput, validation: str) -> None:
        super().__init__(reader, AllowAll(), StopFlag(), dry_run=True, input_device=input_device)
        self.dry_run = False
        self.validation = validation
        self.presses: list[str] = []

    @staticmethod
    def _secure() -> bool:
        return False

    def _point_at(self, el: Element, snap: Snapshot | None = None) -> bool:
        return True

    def _press(self, combo: str) -> bool:
        self.presses.append(combo)
        return True

    def _front_same(self, snap: Snapshot | None) -> bool:
        same = bool(super()._front_same(snap))
        if self.validation == "_front_same":
            self.stop.set()
        return same

    def _pointer_allowed(self, line: str) -> Result | None:
        allowed = super()._pointer_allowed(line)
        if self.validation == "_pointer_allowed":
            self.stop.set()
        return allowed

    def _verify_target(self, el: Element | None, snap: Snapshot | None, line: str,
                       require_focus: bool = False) -> Result | None:
        changed = super()._verify_target(el, snap, line, require_focus=require_focus)
        if self.validation == "_verify_target":
            self.stop.set()
        return changed

    def _seen_dispatch_changed(self, action: Action, snapshot: Snapshot | None, line: str) -> Result | None:
        changed = super()._seen_dispatch_changed(action, snapshot, line)
        if self.validation == "_seen_dispatch_changed":
            self.stop.set()
        return changed


@pytest.fixture(autouse=True)
def isolated_target() -> Iterator[None]:
    command_target.clear()
    try:
        yield
    finally:
        command_target.clear()


def _snapshot(*elements: Element) -> Snapshot:
    return Snapshot(app=dict(APP), elements=list(elements))


def _row() -> tuple[Element, dict[str, dict[str, object]]]:
    element = Element(id=1, role="AXRow", kind="row", label="dos.txt", frame=FRAME, handle="row")
    nodes = {"row": {"AXRole": "AXRow", "AXTitle": "dos.txt", "AXEnabled": True}}
    return element, nodes


def _button() -> tuple[Element, dict[str, dict[str, object]]]:
    element = Element(id=1, role="AXButton", kind="button", label="Archivo", frame=FRAME, handle="b")
    nodes = {"b": {"AXRole": "AXButton", "AXTitle": "Archivo", "AXEnabled": True}}
    return element, nodes


def test_point_click_does_not_dispatch_when_stop_arrives_during_front_check() -> None:
    element, nodes = _button()
    input_device = RecordingInput()
    executor = StopOnValidationExecutor(FakeReader(nodes), input_device, "_front_same")

    result = executor._do_point(parse_line("press #1 300 200"), element, _snapshot(element), None)

    assert result.status == STOPPED
    assert input_device.clicks == []


@pytest.mark.parametrize("validation", ["_front_same", "_pointer_allowed", "_verify_target", "_seen_dispatch_changed"])
def test_open_does_not_double_click_when_stop_arrives_during_validation(validation: str) -> None:
    element, nodes = _row()
    input_device = RecordingInput()
    executor = StopOnValidationExecutor(FakeReader(nodes), input_device, validation)

    result = executor._do_open(parse_line("open #1"), element, _snapshot(element), None)

    assert result.status == STOPPED
    assert input_device.clicks == []


@pytest.mark.parametrize("validation", ["_pointer_allowed", "_seen_dispatch_changed"])
def test_focus_does_not_fallback_click_when_stop_arrives_during_validation(validation: str) -> None:
    element, nodes = _button()
    input_device = RecordingInput()
    executor = StopOnValidationExecutor(FakeReader(nodes), input_device, validation)

    fallback, refused = executor._focus(parse_line("focus #1"), element, _snapshot(element), None, check_secure=False)

    assert fallback is None and refused is not None and refused.status == STOPPED
    assert input_device.clicks == []


def test_menu_does_not_select_row_when_stop_arrives_during_target_verification() -> None:
    element, nodes = _row()
    nodes.update({"row": {"AXRole": "AXRow", "AXTitle": "dos.txt", "AXParent": "list"},
                  "list": {"AXRole": "AXOutline", "AXParent": "win", "AXEnabled": True},
                  "win": {"AXRole": "AXWindow"}})
    reader = FakeReader(nodes)
    reader.ax.AS.actions["list"] = ["AXShowMenu"]
    input_device = RecordingInput()
    executor = StopOnValidationExecutor(reader, input_device, "_verify_target")

    result = executor._do_menu(parse_line("menu #1"), element, _snapshot(element), None)

    assert result.status == STOPPED
    assert reader.ax.sets == [] and reader.ax.AS.performed == [] and input_device.clicks == []


def test_menu_does_not_right_click_when_stop_arrives_during_pointer_check() -> None:
    element, nodes = _button()
    reader = FakeReader(nodes)
    reader.ax.hit = element.handle
    input_device = RecordingInput()
    executor = StopOnValidationExecutor(reader, input_device, "_pointer_allowed")

    result = executor._do_menu(parse_line("menu #1"), element, _snapshot(element), None)

    assert result.status == STOPPED
    assert input_device.clicks == [] and reader.ax.AS.performed == [] and executor.presses == []
