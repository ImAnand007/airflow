from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import copyguard, host
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, Result, Executor
from runtime.safety import AllowAll

APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1, "path": "/Applications/Notes.app"}


class FakeGuards:
    def __init__(self, state: dict[str, object]) -> None:
        self.state = state

    def secure_input_active(self) -> bool:
        error = self.state["error"]
        if error is not None:
            raise error

        return bool(self.state["active"])


class FakeHost:
    def __init__(self, state: dict[str, object]) -> None:
        self.guards = FakeGuards(state)


@pytest.fixture(autouse=True)
def fake_host() -> Iterator[dict[str, object]]:
    state: dict[str, object] = {"active": False, "error": None}
    host.set_host(FakeHost(state))
    yield state
    command_target.clear()
    host.set_host(None)


class FakeAX:
    def __init__(self, nodes: dict[str, dict[str, object]] | None = None,
                 fail_focus: bool = False) -> None:
        self.nodes = nodes or {}
        self.fail_focus = fail_focus

    def app_element(self, pid: int) -> str:
        return f"app{pid}"

    def attr_raw(self, handle: str, name: str) -> object:
        if self.fail_focus and name == "AXFocusedUIElement":
            raise RuntimeError("unreadable focus")

        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle: str, names: list[str]) -> dict[str, object]:
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle: str, name: str, value: object) -> int:
        return 0


class FakeReader:
    def __init__(self, ax: FakeAX | None = None) -> None:
        self.ax = ax or FakeAX()

    def front(self) -> dict[str, object]:
        return dict(APP)

    def actual_front(self) -> dict[str, object]:
        return dict(APP)


class RecordingExecutor(Executor):
    def __init__(self, reader: FakeReader) -> None:
        super().__init__(reader, AllowAll())
        self.ran: list[str] = []
        self.puts: list[str] = []

    def _record(self, action, element, snapshot, risk) -> Result:
        self.ran.append(action.line())
        return Result(DONE, action.line())

    _do_press = _record
    _do_open = _record
    _do_menu = _record
    _do_key = _record
    _do_copy_page = _record

    def _put(self, line: str, text: str) -> Result:
        self.puts.append(text)
        return Result(DONE, line, text[:200])


def element(label: str = "nota", handle: str = "field", **kw: object) -> Element:
    return Element(id=kw.pop("id", 1), role=kw.pop("role", "AXTextField"),
                   kind=kw.pop("kind", "textfield"), label=label, handle=handle, **kw)


def snapshot(*elements: Element) -> Snapshot:
    return Snapshot(app=APP, elements=list(elements))


def live_nodes(label: str = "nota", **attrs: object) -> dict[str, dict[str, object]]:
    return {"app1": {"AXFocusedUIElement": "field"},
            "field": {"AXRole": "AXTextField", "AXTitle": label, **attrs}}


def target_node(role: str, title: str) -> dict[str, object]:
    return {"AXRole": role, "AXTitle": title, "AXEnabled": True}


@pytest.mark.parametrize("line", ["press #1", "menu #1", "open #1"])
@pytest.mark.parametrize("label", ["Copy", "Cut", "Edit > Copy", "Edición > Cortar", "Copiar", "Cortar"])
def test_explicit_copy_or_cut_controls_are_copy_actions(line: str, label: str) -> None:
    target = element(label, role="AXMenuItem", kind="menuitem")

    assert copyguard.is_copy_action(parse_line(line), target)


@pytest.mark.parametrize("shortcut", ["cmd+c", "command+c", "cmd+x", "command+x"])
def test_accessibility_shortcut_equivalents_are_copy_actions(shortcut: str) -> None:
    target = element("Duplicate", role="AXMenuItem", kind="menu", shortcut=shortcut)

    assert copyguard.is_copy_action(parse_line("press #1"), target)


def test_non_clipboard_shortcuts_are_not_copy_actions() -> None:
    target = element("Paste", role="AXMenuItem", kind="menu", shortcut="cmd+v")

    assert not copyguard.is_copy_action(parse_line("press #1"), target)


@pytest.mark.parametrize("label", ["Copy link", "Copyright", "Copy of note", "Cut off",
                                   "Copiar enlace", "Recortar"])
def test_plain_text_containing_copy_or_cut_is_not_a_copy_action(label: str) -> None:
    target = element(label, role="AXButton", kind="button")

    assert not copyguard.is_copy_action(parse_line("press #1"), target)


def test_copy_page_is_a_copy_action() -> None:
    assert copyguard.is_copy_action(parse_line("copy_page"))


def test_enter_on_a_focused_copy_control_is_a_copy_action() -> None:
    focused = element("Copy", role="AXMenuItem", kind="menuitem", focused=True)

    assert copyguard.is_copy_action(parse_line("key enter"), snapshot=snapshot(focused))


@pytest.mark.parametrize("line", ["press #2", "menu #2", "open #2"])
@pytest.mark.parametrize("label", ["Copy", "Cut", "Edit > Copy", "Edición > Copiar", "Copiar", "Cortar"])
def test_copy_or_cut_controls_refuse_a_secure_focus(line: str, label: str) -> None:
    secure = element("PIN", focused=True, secure=True, subrole="AXSecureTextField")
    target = element(label, handle="copy", id=2, role="AXMenuItem", kind="menu")
    nodes = live_nodes("PIN", AXSubrole="AXSecureTextField")
    nodes["copy"] = target_node("AXMenuItem", label.rsplit(" > ", 1)[-1])
    executor = RecordingExecutor(FakeReader(FakeAX(nodes)))

    result = executor.run(parse_line(line), snapshot(secure, target), "en")

    assert result.status == FAILED
    assert result.detail == copyguard.COPY_REFUSAL
    assert executor.ran == []


@pytest.mark.parametrize("shortcut", ["cmd+c", "cmd+x"])
def test_menu_item_with_a_copy_or_cut_shortcut_refuses_a_secure_focus(shortcut: str) -> None:
    secure = element("PIN", focused=True, secure=True)
    target = element("Duplicate", handle="copy", id=2, role="AXMenuItem", kind="menu",
                     shortcut=shortcut)
    nodes = live_nodes("PIN", AXSubrole="AXSecureTextField")
    nodes["copy"] = target_node("AXMenuItem", "Duplicate")
    executor = RecordingExecutor(FakeReader(FakeAX(nodes)))

    result = executor.run(parse_line("press #2"), snapshot(secure, target), "en")

    assert result.status == FAILED and result.detail == copyguard.COPY_REFUSAL and executor.ran == []


def test_enter_on_a_focused_copy_control_refuses_active_secure_input(
        fake_host: dict[str, object]) -> None:
    fake_host["active"] = True
    focused = element("Copy", handle="copy", role="AXMenuItem", kind="menuitem", focused=True)
    executor = RecordingExecutor(FakeReader(FakeAX({"copy": target_node("AXMenuItem", "Copy")})))

    result = executor.run(parse_line("key enter"), snapshot(focused), "en")

    assert result.status == FAILED and result.detail == copyguard.COPY_REFUSAL and executor.ran == []


@pytest.mark.parametrize("line", ["press #2", "menu #2"])
def test_copy_control_refuses_when_live_focus_cannot_be_read(line: str) -> None:
    target = element("Copy", handle="copy", id=2, role="AXMenuItem", kind="menu")
    nodes = {"copy": target_node("AXMenuItem", "Copy")}
    executor = RecordingExecutor(FakeReader(FakeAX(nodes, fail_focus=True)))

    result = executor.run(parse_line(line), snapshot(target), "en")

    assert result.status == FAILED and result.detail == copyguard.COPY_REFUSAL and executor.ran == []


def test_copy_page_refuses_a_secure_focus() -> None:
    secure = element("PIN", focused=True, secure=True)
    executor = RecordingExecutor(FakeReader(FakeAX(live_nodes("PIN"))))

    result = executor.run(parse_line("copy_page"), snapshot(secure), "en")

    assert result.status == FAILED and result.detail == copyguard.COPY_REFUSAL and executor.ran == []


def test_copy_page_refuses_active_secure_input(fake_host: dict[str, object]) -> None:
    fake_host["active"] = True
    executor = RecordingExecutor(FakeReader(FakeAX(live_nodes())))

    result = executor.run(parse_line("copy_page"), snapshot(element("nota", focused=True)), "en")

    assert result.status == FAILED and result.detail == copyguard.COPY_REFUSAL and executor.ran == []


def test_press_copy_control_is_allowed_when_the_focus_is_not_protected() -> None:
    focused = element("nota", focused=True)
    target = element("Edit > Copy", handle="copy", id=2, role="AXMenuItem", kind="menu")
    nodes = live_nodes()
    nodes["copy"] = target_node("AXMenuItem", "Copy")
    executor = RecordingExecutor(FakeReader(FakeAX(nodes)))

    result = executor.run(parse_line("press #2"), snapshot(focused, target), "en")

    assert result.status == DONE and executor.ran == ["press #2"]


def test_press_label_containing_copy_is_allowed_with_a_secure_focus() -> None:
    secure = element("PIN", focused=True, secure=True)
    target = element("Copy link", handle="link", id=2, role="AXButton", kind="button")
    nodes = live_nodes("PIN", AXSubrole="AXSecureTextField")
    nodes["link"] = target_node("AXButton", "Copy link")
    executor = RecordingExecutor(FakeReader(FakeAX(nodes)))

    result = executor.run(parse_line("press #2"), snapshot(secure, target), "en")

    assert result.status == DONE and executor.ran == ["press #2"]


def test_literal_copy_is_allowed_next_to_a_secure_field() -> None:
    secure = element("PIN", focused=True, secure=True)
    executor = RecordingExecutor(FakeReader(FakeAX(live_nodes("PIN"))))

    result = executor.run(parse_line('copy "hola"'), snapshot(secure), "en")

    assert result.status == DONE and executor.puts == ["hola"]


def test_key_copy_is_allowed_when_live_focus_is_not_protected() -> None:
    executor = RecordingExecutor(FakeReader(FakeAX(live_nodes())))

    result = executor.run(parse_line("key cmd+c"), snapshot(), "en")

    assert result.status == DONE and executor.ran == ["key cmd+c"]


def test_copy_page_is_allowed_when_the_focus_is_not_protected() -> None:
    executor = RecordingExecutor(FakeReader(FakeAX(live_nodes())))

    result = executor.run(parse_line("copy_page"), snapshot(), "en")

    assert result.status == DONE and executor.ran == ["copy_page"]
