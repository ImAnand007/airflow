from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from runtime import copyguard, host, preferences
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, REFUSED, Result, Executor
from runtime.safety import AllowAll, DenyAll

APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1, "path": "/Applications/Notes.app"}
OTHER = {"name": "Music", "bundle_id": "com.apple.Music", "pid": 2, "path": "/Applications/Music.app"}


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
                 fail_focus: bool = False, fail_attrs: bool = False) -> None:
        self.nodes = nodes or {}
        self.fail_focus = fail_focus
        self.fail_attrs = fail_attrs
        self.raw_reads: list[tuple[str, str]] = []
        self.attr_reads: list[tuple[str, tuple[str, ...]]] = []

    def app_element(self, pid: int) -> str:
        return f"app{pid}"

    def attr_raw(self, handle: str, name: str) -> object:
        self.raw_reads.append((handle, name))
        if self.fail_focus and name == "AXFocusedUIElement":
            raise RuntimeError("unreadable focus")

        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle: str, names: list[str]) -> dict[str, object]:
        self.attr_reads.append((handle, tuple(names)))
        if self.fail_attrs:
            raise RuntimeError("unreadable attributes")
        node = self.nodes.get(handle)
        if node is None:
            return {}

        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle: str, name: str, value: object) -> int:
        return 0


class FakeReader:
    def __init__(self, ax: FakeAX | None = None, front: dict[str, object] | None = None) -> None:
        self.ax = ax or FakeAX()
        self.front_record = dict(front or APP)

    def front(self) -> dict[str, object]:
        return dict(self.front_record)

    def actual_front(self) -> dict[str, object]:
        return dict(self.front_record)


class RecordingExecutor(Executor):
    def __init__(self, reader: FakeReader, confirmer=None) -> None:
        super().__init__(reader, confirmer or AllowAll())
        self.copy_ran: list[str] = []
        self.key_ran: list[str] = []

    def _do_copy(self, action, element, snapshot, risk) -> Result:
        self.copy_ran.append(action.line())
        return Result(DONE, action.line())

    def _do_key(self, action, element, snapshot, risk) -> Result:
        self.key_ran.append(action.line())
        return Result(DONE, action.line())


class CopyProbeExecutor(Executor):
    def __init__(self, reader: FakeReader, confirmer=None) -> None:
        super().__init__(reader, confirmer or AllowAll())
        self.puts: list[str] = []
        self.shortcuts: list[str] = []

    def _put(self, line: str, text: str) -> Result:
        self.puts.append(text)
        return Result(DONE, line, text[:200])

    def _send_shortcut(self, action, risk) -> Result:
        self.shortcuts.append(action.line())
        return Result(DONE, action.line())


class KeyProbeExecutor(Executor):
    def __init__(self, reader: FakeReader, confirmer=None) -> None:
        super().__init__(reader, confirmer or AllowAll())
        self.presses: list[str] = []

    def _press(self, combo: str) -> bool:
        self.presses.append(combo)
        return True


def element(label: str = "nota", handle: str = "h1", **kw: object) -> Element:
    return Element(id=1, role=kw.pop("role", "AXTextField"), kind=kw.pop("kind", "textfield"),
                   label=label, handle=handle, **kw)


def snapshot(*elements: Element, bundle: str = "com.apple.Notes") -> Snapshot:
    return Snapshot(app={"name": "App", "bundle_id": bundle, "pid": 1}, elements=list(elements))


def focused_nodes(label: str = "nota", **attrs: object) -> dict[str, dict[str, object]]:
    return {"app1": {"AXFocusedUIElement": "field"},
            "field": {"AXRole": "AXTextField", "AXTitle": label, **attrs}}


@pytest.mark.parametrize("line", ["copy", "key cmd+c", "key command+c", "key cmd+x"])
def test_copy_actions_refuse_a_snapshot_secure_field(line: str) -> None:
    field = element("PIN", focused=True, subrole="AXSecureTextField")
    executor = RecordingExecutor(FakeReader(FakeAX(focused_nodes("PIN"))))

    result = executor.run(parse_line(line), snapshot(field), "en")

    assert result.status == FAILED
    assert result.detail == copyguard.COPY_REFUSAL
    assert executor.copy_ran == [] and executor.key_ran == []


def test_plain_copy_refuses_a_password_label_without_the_secure_flag() -> None:
    field = element("Contraseña", focused=True)
    executor = RecordingExecutor(FakeReader(FakeAX(focused_nodes("Contraseña"))))

    result = executor.run(parse_line("copy"), snapshot(field), "en")

    assert result.status == FAILED and executor.copy_ran == []


def test_plain_copy_refuses_a_secure_live_focus_a_newer_snapshot_missed() -> None:
    nodes = {"app1": {"AXFocusedUIElement": "field"},
             "field": {"AXRole": "AXTextField", "AXSubrole": "AXSecureTextField"}}
    executor = RecordingExecutor(FakeReader(FakeAX(nodes)))

    result = executor.run(parse_line("copy"), snapshot(), "en")

    assert result.status == FAILED and executor.copy_ran == []


def test_plain_copy_refuses_a_credential_label_on_the_live_focus() -> None:
    executor = RecordingExecutor(FakeReader(FakeAX(focused_nodes("Search password"))))

    result = executor.run(parse_line("copy"), snapshot(), "en")

    assert result.status == FAILED and executor.copy_ran == []


def test_plain_copy_refuses_when_system_secure_input_is_active(fake_host: dict[str, object]) -> None:
    fake_host["active"] = True
    executor = RecordingExecutor(FakeReader(FakeAX(focused_nodes())))

    result = executor.run(parse_line("copy"), snapshot(element("nota", focused=True)), "en")

    assert result.status == FAILED and executor.copy_ran == []


def test_plain_copy_fails_closed_when_live_focus_cannot_be_read() -> None:
    executor = RecordingExecutor(FakeReader(FakeAX(fail_focus=True)))

    result = executor.run(parse_line("copy"), snapshot(), "en")

    assert result.status == FAILED and executor.copy_ran == []


def test_plain_copy_fails_closed_when_live_attributes_cannot_be_read() -> None:
    executor = RecordingExecutor(FakeReader(FakeAX(focused_nodes(), fail_attrs=True)))

    result = executor.run(parse_line("copy"), snapshot(), "en")

    assert result.status == FAILED and executor.copy_ran == []


@pytest.mark.parametrize("target, live", [
    (element("nota", secure=True), {"AXRole": "AXTextField", "AXTitle": "nota"}),
    (element("nota", subrole="AXSecureTextField"), {"AXRole": "AXTextField", "AXTitle": "nota"}),
    (element("Contraseña"), {"AXRole": "AXTextField"}),
    (element("nota"), {"AXRole": "AXTextField", "AXTitle": "nota", "AXSubrole": "AXSecureTextField"}),
])
def test_copy_element_refuses_secure_or_credential_targets(target: Element, live: dict[str, object]) -> None:
    reader = FakeReader(FakeAX({"h1": live}))
    executor = CopyProbeExecutor(reader)

    result = executor.run(parse_line("copy #1"), snapshot(target), "en")

    assert result.status == FAILED and executor.puts == []


def test_key_copy_refuses_a_secure_live_focus() -> None:
    nodes = {"app1": {"AXFocusedUIElement": "field"},
             "field": {"AXRole": "AXTextField", "AXSubrole": "AXSecureTextField"}}
    executor = KeyProbeExecutor(FakeReader(FakeAX(nodes)))

    result = executor.run(parse_line("key cmd+c"), snapshot(), "en")

    assert result.status == FAILED and executor.presses == []


def test_literal_copy_still_writes_its_quoted_text_next_to_a_secure_field() -> None:
    field = element("PIN", handle="field", focused=True, secure=True)
    executor = CopyProbeExecutor(FakeReader(FakeAX(focused_nodes("PIN"))))

    result = executor.run(parse_line('copy "hola"'), snapshot(field), "en")

    assert (result.status, executor.puts) == (DONE, ["hola"])


def test_normal_key_copy_still_presses_the_shortcut() -> None:
    executor = KeyProbeExecutor(FakeReader(FakeAX(focused_nodes())))

    result = executor.run(parse_line("key cmd+c"), snapshot(), "en")

    assert (result.status, executor.presses) == (DONE, ["cmd+c"])


def test_terminal_copy_key_still_needs_confirmation() -> None:
    executor = KeyProbeExecutor(FakeReader(FakeAX()), DenyAll())

    result = executor.run(parse_line("key cmd+c"), snapshot(bundle="com.apple.Terminal"), "en")

    assert (result.status, result.risk, executor.presses) == (REFUSED, "terminal", [])


@pytest.fixture
def background(tmp_path: Path) -> Iterator[None]:
    preferences.save(preferences.Preferences(background=True), path=tmp_path / "settings.json")
    yield
    command_target.clear()
    preferences.reset()


def pinned_reader(field: dict[str, object]) -> FakeReader:
    reader = FakeReader(FakeAX({"app1": {"AXFocusedWindow": "win", "AXMainWindow": "win",
                                         "AXFocusedUIElement": "field"},
                                "win": {"AXRole": "AXWindow", "AXWindowNumber": 7},
                                "field": {"AXWindow": "win", **field}}))
    assert command_target.pin(reader) is not None
    reader.front_record = dict(OTHER)
    return reader


def test_pinned_copy_never_reads_selected_text_of_a_credential_field(background: None) -> None:
    reader = pinned_reader({"AXRole": "AXTextArea", "AXTitle": "Password",
                            "AXSelectedText": "hunter2"})
    executor = CopyProbeExecutor(reader)

    result = executor.run(parse_line("copy"), snapshot(), "en")

    assert result.status == FAILED and executor.puts == [] and executor.shortcuts == []
    assert ("field", "AXSelectedText") not in reader.ax.raw_reads
    assert all("AXSelectedText" not in names and "AXValue" not in names for _, names in reader.ax.attr_reads)


def test_pinned_copy_never_reads_selected_text_when_focus_cannot_be_read(background: None) -> None:
    reader = pinned_reader({"AXRole": "AXTextArea", "AXTitle": "Password",
                            "AXSelectedText": "hunter2"})
    reader.ax.fail_attrs = True
    executor = CopyProbeExecutor(reader)

    result = executor.run(parse_line("copy"), snapshot(), "en")

    assert result.status == FAILED and executor.puts == []
    assert ("field", "AXSelectedText") not in reader.ax.raw_reads
