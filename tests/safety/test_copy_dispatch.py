from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from runtime import copydispatch, copyguard, host, keys
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import AX_ACTION_UNSUPPORTED, DONE, FAILED, Executor, Result
from runtime.safety import AllowAll

APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1, "path": "/Applications/Notes.app"}


class FakeGuards:
    def __init__(self, state: dict[str, object]) -> None:
        self.state = state

    def secure_input_active(self) -> bool:
        return bool(self.state["secure"])


class FakeHost:
    def __init__(self, state: dict[str, object]) -> None:
        self.guards = FakeGuards(state)


@pytest.fixture(autouse=True)
def environment() -> Iterator[dict[str, object]]:
    state: dict[str, object] = {"secure": False}
    host.set_host(FakeHost(state))
    try:
        yield state
    finally:
        command_target.clear()
        host.set_host(None)
        keys.acting_on(None)


class FakeAS:
    def __init__(self, error: int = 0) -> None:
        self.error = error
        self.performed: list[tuple[object, str]] = []

    def AXUIElementPerformAction(self, handle: object, name: str) -> int:
        self.performed.append((handle, name))
        return self.error


class FakeAX:
    def __init__(self, nodes: dict[str, dict[str, object]], error: int = 0,
                 hit: object = None) -> None:
        self.nodes = nodes
        self.AS = FakeAS(error)
        self.hit = hit
        self.sets: list[tuple[object, str, object]] = []

    def app_element(self, pid: int) -> str:
        return f"app{pid}"

    def attr_raw(self, handle: object, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle: object, name: str) -> object:
        return self.attr_raw(handle, name)

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle: object, name: str, value: object) -> int:
        self.sets.append((handle, name, value))
        return 0

    def element_at(self, pid: int, x: float, y: float) -> object:
        return self.hit


class FakeReader:
    def __init__(self, ax: FakeAX) -> None:
        self.ax = ax

    def front(self) -> dict[str, object]:
        return dict(APP)

    def actual_front(self) -> dict[str, object]:
        return dict(APP)


class ProbeExecutor(Executor):
    def __init__(self, reader: FakeReader) -> None:
        super().__init__(reader, AllowAll())
        self.after_point: Callable[[], None] | None = None
        self.after_hardware: Callable[[], None] | None = None
        self.after_verify_target: Callable[[], None] | None = None
        self.presses: list[str] = []
        self.clicks: list[tuple[float, float]] = []

    def _verify_target(self, el, snap, line: str, require_focus: bool = False) -> Result | None:
        result = super()._verify_target(el, snap, line, require_focus)
        if result is None and self.after_verify_target is not None:
            self.after_verify_target()

        return result

    def _point_at(self, el, snap=None) -> bool:
        if self.after_point is not None:
            self.after_point()

        return True

    def _press(self, combo: str) -> bool:
        self.presses.append(combo)
        return True

    def _click_verified(self, x: float, y: float) -> None:
        self.clicks.append((x, y))

    def _hardware_input_allowed(self, line: str) -> Result | None:
        if self.after_hardware is not None:
            self.after_hardware()

        return None


def element(label: str = "Copy", handle: object = "copy", **kw: object) -> Element:
    frame = kw.pop("frame", [100.0, 50.0, 60.0, 20.0])
    return Element(id=kw.pop("id", 2), role=kw.pop("role", "AXButton"),
                   kind=kw.pop("kind", "button"), label=label, handle=handle, frame=frame, **kw)


def field() -> Element:
    return Element(id=1, role="AXTextField", kind="textfield", label="Body", handle="field", focused=True)


def snapshot(*elements: Element) -> Snapshot:
    return Snapshot(app=dict(APP), elements=list(elements))


def benign_nodes(label: str = "Copy", role: str = "AXButton") -> dict[str, dict[str, object]]:
    return {"app1": {"AXFocusedUIElement": "field"},
            "field": {"AXRole": "AXTextField", "AXTitle": "Body"},
            "copy": {"AXRole": role, "AXTitle": label, "AXEnabled": True}}


def secure_nodes() -> dict[str, dict[str, object]]:
    return {"AXRole": "AXTextField", "AXTitle": "PIN", "AXSubrole": "AXSecureTextField"}


@pytest.mark.parametrize("line", ["press #2", "open #2"])
@pytest.mark.parametrize("label", ["Copy", "Cut"])
def test_copy_control_refuses_a_secure_focus_that_appears_during_pointer_motion(
        line: str, label: str) -> None:
    nodes = benign_nodes(label)
    reader = FakeReader(FakeAX(nodes))
    executor = ProbeExecutor(reader)

    def switch_focus() -> None:
        nodes["app1"]["AXFocusedUIElement"] = "secret"
        nodes["secret"] = secure_nodes()

    executor.after_point = switch_focus

    result = executor.run(parse_line(line), snapshot(field(), element(label)), "en")

    assert (result.status, result.detail) == (FAILED, copyguard.COPY_REFUSAL)
    assert reader.ax.AS.performed == [] and executor.clicks == [] and executor.presses == []


def test_copy_control_refuses_a_live_target_that_becomes_protected_during_pointer_motion() -> None:
    nodes = benign_nodes()
    reader = FakeReader(FakeAX(nodes))
    executor = ProbeExecutor(reader)
    executor.after_point = lambda: nodes.__setitem__("copy", secure_nodes())

    result = executor.run(parse_line("press #2"), snapshot(field(), element()), "en")

    assert (result.status, result.detail) == (FAILED, copyguard.COPY_REFUSAL)
    assert reader.ax.AS.performed == []


def test_copy_control_refuses_a_secure_focus_that_appears_before_axpress() -> None:
    nodes = benign_nodes()
    reader = FakeReader(FakeAX(nodes))
    executor = ProbeExecutor(reader)

    def switch_focus() -> None:
        nodes["app1"]["AXFocusedUIElement"] = "secret"
        nodes["secret"] = secure_nodes()

    executor.after_verify_target = switch_focus

    result = executor.run(parse_line("press #2"), snapshot(field(), element()), "en")

    assert (result.status, result.detail) == (FAILED, copyguard.COPY_REFUSAL)
    assert reader.ax.AS.performed == []


def test_copy_control_refuses_secure_input_that_switches_on_during_pointer_motion(
        environment: dict[str, object]) -> None:
    reader = FakeReader(FakeAX(benign_nodes()))
    executor = ProbeExecutor(reader)
    executor.after_point = lambda: environment.__setitem__("secure", True)

    result = executor.run(parse_line("press #2"), snapshot(field(), element()), "en")

    assert (result.status, result.detail) == (FAILED, copyguard.COPY_REFUSAL)
    assert reader.ax.AS.performed == []


@pytest.mark.parametrize("line", ["key enter", "key space"])
def test_focused_copy_control_refuses_secure_input_that_switches_on_before_press(
        environment: dict[str, object], line: str) -> None:
    focused = element(handle="copy", role="AXMenuItem", kind="menuitem", focused=True)
    nodes = {"app1": {"AXFocusedUIElement": "copy"},
             "copy": {"AXRole": "AXMenuItem", "AXTitle": "Copy", "AXEnabled": True}}
    reader = FakeReader(FakeAX(nodes))
    executor = ProbeExecutor(reader)
    executor.after_hardware = lambda: environment.__setitem__("secure", True)

    result = executor.run(parse_line(line), Snapshot(app=dict(APP), elements=[focused]), "en")

    assert (result.status, result.detail) == (FAILED, copyguard.COPY_REFUSAL)
    assert executor.presses == []


def test_benign_copy_control_still_activates_through_accessible_axpress() -> None:
    reader = FakeReader(FakeAX(benign_nodes()))
    executor = ProbeExecutor(reader)

    result = executor.run(parse_line("press #2"), snapshot(field(), element()), "en")

    assert result.status == DONE
    assert reader.ax.AS.performed == [("copy", "AXPress")]
    assert executor.clicks == []


@pytest.mark.parametrize("line", ["press #2", "open #2"])
@pytest.mark.parametrize("label", ["Copy", "Cut"])
def test_seen_copy_or_cut_control_is_not_clicked(line: str, label: str) -> None:
    target = element(label, handle=None, role="AXRow", kind="row", seen=True)
    reader = FakeReader(FakeAX({}))
    executor = ProbeExecutor(reader)

    result = executor.run(parse_line(line), snapshot(target), "en")

    assert (result.status, result.detail) == (FAILED, copydispatch.SEEN_COPY_REFUSAL)
    assert reader.ax.AS.performed == [] and executor.clicks == []


@pytest.mark.parametrize("label", ["Copy", "Cut"])
def test_copy_control_with_unsupported_axpress_is_not_clicked(label: str) -> None:
    reader = FakeReader(FakeAX(benign_nodes(label), error=AX_ACTION_UNSUPPORTED, hit="copy"))
    executor = ProbeExecutor(reader)

    result = executor.run(parse_line("press #2"), snapshot(field(), element(label)), "en")

    assert result.status == FAILED and "not touched at a guess" in result.detail
    assert reader.ax.AS.performed == [("copy", "AXPress")]
    assert executor.clicks == []


def test_row_copy_control_open_uses_accessible_axpress_instead_of_double_click() -> None:
    target = element(role="AXRow", kind="row")
    reader = FakeReader(FakeAX(benign_nodes(role="AXRow"), hit="copy"))
    executor = ProbeExecutor(reader)

    result = executor.run(parse_line("open #2"), snapshot(field(), target), "en")

    assert result.status == DONE
    assert reader.ax.AS.performed == [("copy", "AXPress")]
    assert executor.clicks == []


def test_row_copy_control_open_with_unsupported_axpress_is_not_selected_or_clicked() -> None:
    target = element("Cut", role="AXCell", kind="cell")
    reader = FakeReader(FakeAX(benign_nodes("Cut", role="AXCell"), error=AX_ACTION_UNSUPPORTED, hit="copy"))
    executor = ProbeExecutor(reader)

    result = executor.run(parse_line("open #2"), snapshot(field(), target), "en")

    assert result.status == FAILED
    assert reader.ax.AS.performed == [("copy", "AXPress")]
    assert reader.ax.sets == [] and executor.clicks == []


def test_unrelated_control_with_unsupported_axpress_still_clicks_verified_hit() -> None:
    target = element("Archivo", handle="button")
    nodes = {"button": {"AXRole": "AXButton", "AXTitle": "Archivo", "AXEnabled": True}}
    reader = FakeReader(FakeAX(nodes, error=AX_ACTION_UNSUPPORTED, hit="button"))
    executor = ProbeExecutor(reader)

    result = executor.run(parse_line("press #2"), snapshot(target), "en")

    assert (result.status, result.fallback) == (DONE, "pixel")
    assert executor.clicks == [(130.0, 60.0)]
