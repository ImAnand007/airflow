from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from runtime import axtree, copyguard, host, keys
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, Executor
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
        axtree.forget_context_menu()
        command_target.clear()
        host.set_host(None)
        keys.acting_on(None)


class FakeAS:
    def __init__(self, nodes: dict[str, dict[str, object]]) -> None:
        self.nodes = nodes
        self.performed: list[tuple[object, str]] = []
        self.on_action: dict[tuple[object, str], Callable[[], None]] = {}

    def AXUIElementCopyActionNames(self, handle: object, _: object) -> tuple[int, list[str]]:
        return 0, list(self.nodes.get(handle, {}).get("actions", ()))

    def AXUIElementPerformAction(self, handle: object, name: str) -> int:
        self.performed.append((handle, name))
        hook = self.on_action.get((handle, name))
        if hook is not None:
            hook()

        return 0


class FakeAX:
    def __init__(self, nodes: dict[str, dict[str, object]]) -> None:
        self.nodes = nodes
        self.AS = FakeAS(nodes)

    def app_element(self, pid: int) -> str:
        return f"app{pid}"

    def attr_raw(self, handle: object, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle: object, name: str) -> object:
        return self.attr_raw(handle, name)

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def element_at(self, pid: int, x: float, y: float) -> object:
        return None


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
        self.presses: list[str] = []
        self.clicks: list[tuple[float, float]] = []

    def _point_at(self, el, snap=None) -> bool:
        if self.after_point is not None:
            self.after_point()

        return True

    def _press(self, combo: str) -> bool:
        self.presses.append(combo)
        return True

    def _click_verified(self, x: float, y: float) -> None:
        self.clicks.append((x, y))


def element(label: str = "Copy", handle: object = "copy", **kw: object) -> Element:
    frame = kw.pop("frame", [100.0, 50.0, 60.0, 20.0])
    return Element(id=kw.pop("id", 2), role=kw.pop("role", "AXMenuItem"),
                   kind=kw.pop("kind", "menuitem"), label=label, handle=handle, frame=frame, **kw)


def field() -> Element:
    return Element(id=1, role="AXTextField", kind="textfield", label="Body", handle="field", focused=True)


def snapshot(*elements: Element) -> Snapshot:
    return Snapshot(app=dict(APP), elements=list(elements))


def menu_nodes(label: str = "Copy", actions: tuple[str, ...] = ()) -> dict[str, dict[str, object]]:
    return {"app1": {"AXFocusedUIElement": "field"},
            "field": {"AXRole": "AXTextField", "AXTitle": "Body"},
            "copy": {"AXRole": "AXMenuItem", "AXTitle": label, "AXEnabled": True, "actions": actions}}


def secure_nodes() -> dict[str, object]:
    return {"AXRole": "AXTextField", "AXTitle": "PIN", "AXSubrole": "AXSecureTextField"}


@pytest.mark.parametrize("label", ["Copy", "Cut"])
def test_copy_menu_refuses_a_secure_focus_that_appears_during_pointer_motion(label: str) -> None:
    nodes = menu_nodes(label)
    reader = FakeReader(FakeAX(nodes))
    executor = ProbeExecutor(reader)

    def switch_focus() -> None:
        nodes["app1"]["AXFocusedUIElement"] = "secret"
        nodes["secret"] = secure_nodes()

    executor.after_point = switch_focus

    result = executor.run(parse_line("menu #2"), snapshot(field(), element(label)), "en")

    assert (result.status, result.detail) == (FAILED, copyguard.COPY_REFUSAL)
    assert reader.ax.AS.performed == [] and executor.clicks == []


def test_copy_menu_refuses_a_live_target_that_becomes_protected_during_pointer_motion() -> None:
    nodes = menu_nodes()
    reader = FakeReader(FakeAX(nodes))
    executor = ProbeExecutor(reader)
    executor.after_point = lambda: nodes.__setitem__("copy", secure_nodes())

    result = executor.run(parse_line("menu #2"), snapshot(field(), element()), "en")

    assert (result.status, result.detail) == (FAILED, copyguard.COPY_REFUSAL)
    assert reader.ax.AS.performed == []


def test_cut_menu_refuses_secure_input_that_switches_on_during_pointer_motion(
        environment: dict[str, object]) -> None:
    reader = FakeReader(FakeAX(menu_nodes("Cut")))
    executor = ProbeExecutor(reader)
    executor.after_point = lambda: environment.__setitem__("secure", True)

    result = executor.run(parse_line("menu #2"), snapshot(field(), element("Cut")), "en")

    assert (result.status, result.detail) == (FAILED, copyguard.COPY_REFUSAL)
    assert reader.ax.AS.performed == [] and executor.clicks == []


@pytest.mark.parametrize("label", ["Copy", "Cut"])
def test_copy_menu_without_axshowmenu_is_not_clicked(label: str) -> None:
    reader = FakeReader(FakeAX(menu_nodes(label)))
    executor = ProbeExecutor(reader)

    result = executor.run(parse_line("menu #2"), snapshot(field(), element(label)), "en")

    assert result.status == FAILED and "cannot be shown by a click" in result.detail
    assert reader.ax.AS.performed == [] and executor.clicks == []


def test_accessible_copy_menu_still_opens_through_axshowmenu() -> None:
    nodes = menu_nodes(actions=("AXShowMenu",))
    nodes["menu"] = {"AXRole": "AXMenu", "AXChildren": ["item"]}
    nodes["item"] = {"AXRole": "AXMenuItem", "AXTitle": "Cortar"}
    reader = FakeReader(FakeAX(nodes))
    reader.ax.AS.on_action[("copy", "AXShowMenu")] = lambda: nodes["copy"].update(AXChildren=["menu"])
    executor = ProbeExecutor(reader)

    result = executor.run(parse_line("menu #2"), snapshot(field(), element()), "en")

    assert result.status == DONE
    assert reader.ax.AS.performed == [("copy", "AXShowMenu")]
    assert executor.clicks == []


def test_accessible_other_menu_still_opens_through_axshowmenu() -> None:
    nodes = menu_nodes("Archivo", actions=("AXShowMenu",))
    nodes["menu"] = {"AXRole": "AXMenu", "AXChildren": ["item"]}
    nodes["item"] = {"AXRole": "AXMenuItem", "AXTitle": "Cortar"}
    reader = FakeReader(FakeAX(nodes))
    reader.ax.AS.on_action[("copy", "AXShowMenu")] = lambda: nodes["copy"].update(AXChildren=["menu"])
    executor = ProbeExecutor(reader)

    result = executor.run(parse_line("menu #2"), snapshot(field(), element("Archivo")), "en")

    assert result.status == DONE
    assert reader.ax.AS.performed == [("copy", "AXShowMenu")]
    assert executor.clicks == []
