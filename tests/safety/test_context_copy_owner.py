from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import axtree, copyguard, host
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, Executor, Result
from runtime.safety import AllowAll

APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1, "path": "/Applications/Notes.app"}
FINDER = {"name": "Finder", "bundle_id": "com.apple.finder", "pid": 1,
          "path": "/System/Library/CoreServices/Finder.app"}
ORDINARY_OWNERS = [
    (APP, {"AXRole": "AXTextArea", "AXTitle": "Notes"}),
    (FINDER, {"AXRole": "AXOutline", "AXTitle": "Documents"}),
]
PROTECTED_OWNERS = [
    {"AXRole": "AXTextField", "AXSubrole": "AXSecureTextField", "AXTitle": "PIN"},
    {"AXRole": "AXTextField", "AXTitle": "Contraseña"},
]


class FakeGuards:
    def secure_input_active(self) -> bool:
        return False


class FakeHost:
    def __init__(self) -> None:
        self.guards = FakeGuards()


@pytest.fixture(autouse=True)
def clean_context_menu() -> Iterator[None]:
    axtree.forget_context_menu()
    host.set_host(FakeHost())
    try:
        yield
    finally:
        command_target.clear()
        axtree.forget_context_menu()
        host.set_host(None)


class FakeAX:
    def __init__(self, nodes: dict[str, dict[str, object]], broken: set[str] | None = None) -> None:
        self.nodes = nodes
        self.broken = broken or set()

    def app_element(self, pid: int) -> str:
        return f"app{pid}"

    def attr_raw(self, handle: str, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle: str, names: list[str]) -> dict[str, object]:
        if handle in self.broken:
            raise RuntimeError("unreadable attributes")
        node = self.nodes.get(handle, {})

        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle: str, name: str, value: object) -> int:
        return 0


class FakeReader:
    def __init__(self, ax: FakeAX, app: dict[str, object]) -> None:
        self.ax = ax
        self.app = app

    def front(self) -> dict[str, object]:
        return dict(self.app)

    def actual_front(self) -> dict[str, object]:
        return dict(self.app)


class RecordingExecutor(Executor):
    def __init__(self, reader: FakeReader) -> None:
        super().__init__(reader, AllowAll())
        self.ran: list[str] = []

    def _record(self, action, element, snapshot, risk) -> Result:
        self.ran.append(action.line())

        return Result(DONE, action.line())

    _do_copy = _record
    _do_key = _record
    _do_press = _record


def copy_item() -> Element:
    return Element(id=1, role="AXMenuItem", kind="menuitem", label="Copy", handle="copy",
                   focused=True, region="context")


def snapshot(*elements: Element, context_menu: bool = True,
             app: dict[str, object] | None = None) -> Snapshot:
    return Snapshot(app=dict(app or APP), elements=list(elements), context_menu=context_menu)


def nodes_with_owner(owner_attrs: dict[str, object] | None) -> dict[str, dict[str, object]]:
    nodes: dict[str, dict[str, object]] = {
        "app1": {"AXFocusedUIElement": "copy"},
        "copy": {"AXRole": "AXMenuItem", "AXTitle": "Copy", "AXEnabled": True},
    }
    if owner_attrs is not None:
        nodes["owner"] = owner_attrs

    return nodes


def run_copy(line: str, nodes: dict[str, dict[str, object]], *, app: dict[str, object] = APP,
             broken: set[str] | None = None) -> tuple[Result, RecordingExecutor]:
    executor = RecordingExecutor(FakeReader(FakeAX(nodes, broken), app))

    return executor.run(parse_line(line), snapshot(copy_item(), app=app), "en"), executor


@pytest.mark.parametrize("line", ["key cmd+c", "press #1", "copy #1"])
@pytest.mark.parametrize("app, owner_attrs", ORDINARY_OWNERS)
def test_context_menu_copy_is_allowed_with_an_ordinary_owner(
        line: str, app: dict[str, object], owner_attrs: dict[str, object]) -> None:
    axtree.note_context_menu("owner")
    nodes = nodes_with_owner(owner_attrs)

    result, executor = run_copy(line, nodes, app=app)

    assert (result.status, executor.ran) == (DONE, [line])


@pytest.mark.parametrize("line", ["key cmd+c", "press #1", "copy #1"])
@pytest.mark.parametrize("owner_attrs", PROTECTED_OWNERS)
def test_context_menu_copy_refuses_a_protected_owner(
        line: str, owner_attrs: dict[str, object]) -> None:
    axtree.note_context_menu("owner")
    nodes = nodes_with_owner(owner_attrs)

    result, executor = run_copy(line, nodes)

    assert (result.status, result.detail, executor.ran) == (FAILED, copyguard.COPY_REFUSAL, [])


@pytest.mark.parametrize("line", ["key cmd+c", "press #1"])
def test_context_menu_copy_refuses_an_unreadable_owner(line: str) -> None:
    axtree.note_context_menu("owner")
    nodes = nodes_with_owner({"AXRole": "AXTextArea", "AXTitle": "Notes"})

    result, executor = run_copy(line, nodes, broken={"owner"})

    assert (result.status, result.detail, executor.ran) == (FAILED, copyguard.COPY_REFUSAL, [])


@pytest.mark.parametrize("line", ["key cmd+c", "press #1"])
def test_context_menu_copy_refuses_a_stale_owner_handle(line: str) -> None:
    axtree.note_context_menu("gone")
    nodes = nodes_with_owner(None)

    result, executor = run_copy(line, nodes)

    assert (result.status, result.detail, executor.ran) == (FAILED, copyguard.COPY_REFUSAL, [])


@pytest.mark.parametrize("line", ["key cmd+c", "press #1"])
def test_context_menu_copy_refuses_after_the_owner_is_forgotten(line: str) -> None:
    axtree.note_context_menu("owner")
    axtree.forget_context_menu()
    nodes = nodes_with_owner({"AXRole": "AXTextArea", "AXTitle": "Notes"})

    result, executor = run_copy(line, nodes)

    assert (result.status, result.detail, executor.ran) == (FAILED, copyguard.COPY_REFUSAL, [])


def test_key_copy_outside_a_context_menu_does_not_require_an_owner() -> None:
    nodes = {"app1": {"AXFocusedUIElement": "field"},
             "field": {"AXRole": "AXTextArea", "AXTitle": "Notes"}}
    executor = RecordingExecutor(FakeReader(FakeAX(nodes), APP))

    result = executor.run(parse_line("key cmd+c"), snapshot(context_menu=False), "en")

    assert (result.status, executor.ran) == (DONE, ["key cmd+c"])


def test_copy_is_allowed_after_a_context_menu_is_forgotten_and_closed() -> None:
    nodes = {"app1": {"AXFocusedUIElement": "field"},
             "field": {"AXRole": "AXTextArea", "AXTitle": "Notes"}}
    axtree.note_context_menu("owner")
    axtree.forget_context_menu()
    executor = RecordingExecutor(FakeReader(FakeAX(nodes), APP))

    result = executor.run(parse_line("key cmd+c"), snapshot(context_menu=False), "en")

    assert (result.status, executor.ran) == (DONE, ["key cmd+c"])
