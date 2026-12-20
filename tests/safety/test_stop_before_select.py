from __future__ import annotations

from collections.abc import Callable

import pytest

from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import AX_ACTION_UNSUPPORTED, STOPPED, Executor, Result
from runtime.safety import AllowAll, Risk, StopFlag

APP = {"name": "App", "bundle_id": "com.example.app", "pid": 7}


class FakeAS:
    def __init__(self) -> None:
        self.performed: list[tuple[object, str]] = []
        self.error = 0
        self.on_perform: Callable[[], None] = lambda: None

    def AXUIElementPerformAction(self, handle: object, name: str) -> int:
        self.performed.append((handle, name))
        self.on_perform()

        return self.error


class FakeAX:
    def app_element(self, pid: int) -> str:
        return f"app{pid}"

    def __init__(self, nodes: dict[str, dict[str, object]]) -> None:
        self.nodes = nodes
        self.AS = FakeAS()
        self.sets: list[tuple[object, str, object]] = []
        self.selection_error = 0

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
        node = self.nodes.get(str(handle), {})

        return {name: node[name] for name in names if name in node}

    def attr(self, handle: object, name: str) -> object:
        return self.nodes.get(str(handle), {}).get(name)

    attr_raw = attr

    def set_attr(self, handle: object, name: str, value: object) -> int:
        self.sets.append((handle, name, value))

        return self.selection_error


class FakeReader:
    def __init__(self, nodes: dict[str, dict[str, object]]) -> None:
        self.ax = FakeAX(nodes)

    def front(self) -> dict[str, object]:
        return dict(APP)


class StoppingExecutor(Executor):
    def __init__(self, reader: FakeReader, stop_during: str) -> None:
        super().__init__(reader, AllowAll(), StopFlag(), dry_run=True)
        self.dry_run = False
        self.stop_during = stop_during
        self.copy_checks = 0

    def _point_at(self, el: Element, snap: Snapshot | None = None) -> bool:
        return True

    def _secure(self) -> bool:
        if self.stop_during == "paste":
            self.stop.set()

        return False

    def _verify_target(self, el: Element | None, snap: Snapshot | None, line: str,
                       require_focus: bool = False) -> Result | None:
        changed = super()._verify_target(el, snap, line, require_focus=require_focus)
        if self.stop_during == "verify":
            self.stop.set()

        return changed

    def _same_selection(self, original: Snapshot | None, destructive_key: bool = False) -> bool:
        if self.stop_during == "selection":
            self.stop.set()
            return True

        return super()._same_selection(original, destructive_key)

    def _copy_refused(self, action: Action, element: Element | None,
                      snapshot: Snapshot | None) -> Result | None:
        refused = super()._copy_refused(action, element, snapshot)
        self.copy_checks += 1
        if self.stop_during == "copy" and self.copy_checks == 2:
            self.stop.set()

        return refused


def _snapshot(element: Element) -> Snapshot:
    return Snapshot(app=dict(APP), elements=[element])


def _element(role: str, kind: str, label: str) -> tuple[Element, dict[str, dict[str, object]]]:
    frame = [100.0, 100.0, 300.0, 20.0]
    element = Element(id=1, role=role, kind=kind, label=label, frame=frame, handle="target")
    nodes = {"target": {"AXRole": role, "AXTitle": label, "AXEnabled": True}}

    return element, nodes


@pytest.mark.parametrize(
    ("role", "kind", "label", "stop_during", "risk"),
    [
        ("AXRow", "row", "dos.txt", "verify", None),
        ("AXRow", "row", "dos.txt", "selection", Risk("delete", "dos.txt")),
        ("AXButton", "button", "Copy", "copy", None),
        ("AXRow", "button", "Paste", "paste", None),
    ],
)
def test_press_does_not_act_when_stop_arrives_during_validation_or_row_selection(
        role: str, kind: str, label: str, stop_during: str, risk: Risk | None) -> None:
    element, nodes = _element(role, kind, label)
    reader = FakeReader(nodes)
    executor = StoppingExecutor(reader, stop_during)

    result = executor._do_press(parse_line("press #1"), element, _snapshot(element), risk)

    assert result.status == STOPPED
    assert reader.ax.sets == [] and reader.ax.AS.performed == []


def test_press_does_not_use_row_fallback_when_stop_arrives_during_failed_ax_press() -> None:
    element, nodes = _element("AXRow", "row", "dos.txt")
    reader = FakeReader(nodes)
    reader.ax.selection_error = 1
    reader.ax.AS.error = AX_ACTION_UNSUPPORTED
    executor = StoppingExecutor(reader, "")

    def stop_after_press() -> None:
        reader.ax.sets.clear()
        executor.stop.set()

    reader.ax.AS.on_perform = stop_after_press
    result = executor._do_press(parse_line("press #1"), element, _snapshot(element), None)

    assert result.status == STOPPED
    assert reader.ax.AS.performed == [("target", "AXPress")]
    assert reader.ax.sets == []
