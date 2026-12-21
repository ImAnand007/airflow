from __future__ import annotations

from runtime.axtree import Element, Snapshot
from runtime.executor import FAILED, STALE, Executor
from runtime.safety import AllowAll

APP = {"name": "App", "bundle_id": "com.example.app", "pid": 7}


class CountingAX:
    def __init__(self, nodes: dict[str, dict[str, object]]) -> None:
        self.nodes = nodes
        self.reads: list[tuple[str, tuple[str, ...]]] = []

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
        self.reads.append((str(handle), tuple(names)))
        node = self.nodes.get(str(handle), {})

        return {name: node[name] for name in names if name in node}

    def attr(self, handle: object, name: str) -> object:
        self.reads.append((str(handle), (name,)))
        return self.nodes.get(str(handle), {}).get(name)

    attr_raw = attr

    def app_element(self, pid: int) -> str:
        return f"app{pid}"


class CountingReader:
    def __init__(self, nodes: dict[str, dict[str, object]]) -> None:
        self.ax = CountingAX(nodes)

    def front(self) -> dict[str, object]:
        return dict(APP)


def element(role: str = "AXButton", kind: str = "button", label: str = "Save",
            **fields: object) -> Element:
    return Element(id=1, role=role, kind=kind, label=label, handle="h1", **fields)


def snapshot(*elements: Element) -> Snapshot:
    return Snapshot(app=dict(APP), elements=list(elements))


def executor_for(nodes: dict[str, dict[str, object]]) -> tuple[Executor, CountingReader]:
    reader = CountingReader(nodes)
    return Executor(reader, AllowAll(), dry_run=True), reader


def test_verify_target_reads_live_attributes_once() -> None:
    target = element()
    executor, reader = executor_for({"h1": {"AXRole": "AXButton", "AXTitle": "Save", "AXEnabled": True}})

    assert executor._verify_target(target, snapshot(target), "press #1") is None
    assert [handle for handle, _ in reader.ax.reads] == ["h1"]


def test_each_verify_target_reads_its_own_attributes() -> None:
    target = element()
    executor, reader = executor_for({"h1": {"AXRole": "AXButton", "AXTitle": "Save", "AXEnabled": True}})
    snap = snapshot(target)

    assert executor._verify_target(target, snap, "press #1") is None
    assert executor._verify_target(target, snap, "press #1") is None
    assert len(reader.ax.reads) == 2


def test_verify_target_still_detects_a_changed_role_from_one_read() -> None:
    target = element()
    executor, reader = executor_for({"h1": {"AXRole": "AXLink", "AXTitle": "Save", "AXEnabled": True}})

    result = executor._verify_target(target, snapshot(target), "press #1")

    assert result.status == STALE
    assert len(reader.ax.reads) == 1


def test_verify_target_still_refuses_a_disabled_element_from_one_read() -> None:
    target = element()
    executor, reader = executor_for({"h1": {"AXRole": "AXButton", "AXTitle": "Save", "AXEnabled": False}})

    result = executor._verify_target(target, snapshot(target), "press #1")

    assert result.status == FAILED and "disabled" in result.detail
    assert len(reader.ax.reads) == 1


def test_verify_target_is_stale_without_a_read_when_the_handle_is_gone() -> None:
    target = Element(id=1, role="AXButton", kind="button", label="Save", handle=None)
    executor, reader = executor_for({"h1": {"AXRole": "AXButton", "AXTitle": "Save"}})

    result = executor._verify_target(target, snapshot(target), "press #1")

    assert result.status == STALE and reader.ax.reads == []


def test_verify_target_still_refuses_a_control_that_became_secure() -> None:
    target = element(role="AXTextField", kind="textfield", label="Name")
    executor, _ = executor_for({"h1": {"AXRole": "AXTextField", "AXTitle": "Name", "AXEnabled": True,
                                       "AXSubrole": "AXSecureTextField"}})

    result = executor._verify_target(target, snapshot(target), 'type #1 "x"')

    assert result.status == STALE and "secure" in result.detail


def test_verify_target_still_refuses_a_secure_control_that_no_longer_is() -> None:
    target = element(role="AXTextField", kind="securefield", label="Password",
                     subrole="AXSecureTextField", secure=True)
    executor, _ = executor_for({"h1": {"AXRole": "AXTextField", "AXTitle": "Password", "AXEnabled": True}})

    result = executor._verify_target(target, snapshot(target), 'type #1 "x"')

    assert result.status == STALE and "secure" in result.detail


def test_verify_target_reads_no_name_attributes_for_an_offscreen_web_control() -> None:
    link = element(role="AXLink", kind="link", label="Article", in_web=True, offscreen=True)
    executor, reader = executor_for({"h1": {"AXRole": "AXLink", "AXEnabled": True}})

    assert executor._verify_target(link, snapshot(link), "press #1") is None
    names = [name for _, group in reader.ax.reads for name in group]
    assert [handle for handle, _ in reader.ax.reads] == ["h1"]
    assert "AXTitle" not in names and "AXDescription" not in names


def test_verify_target_reuses_the_control_read_for_a_child_derived_row() -> None:
    row = element(role="AXRow", kind="row", label="archivo.txt", child_derived=True)
    executor, reader = executor_for({
        "h1": {"AXRole": "AXRow", "AXChildren": [{"AXRole": "AXStaticText", "AXValue": "archivo.txt"}]},
    })

    assert executor._verify_target(row, snapshot(row), "press #1") is None
    assert len(reader.ax.reads) == 2


def test_verify_active_focus_reads_live_attributes_once() -> None:
    field = element(role="AXTextField", kind="textfield", label="Name", focused=True)
    executor, reader = executor_for({"h1": {"AXRole": "AXTextField", "AXTitle": "Name",
                                            "AXEnabled": True, "AXFocused": True}})

    assert executor._verify_active_focus(snapshot(field), 'type "x"') is None
    assert [handle for handle, _ in reader.ax.reads] == ["app7", "h1"]


def test_verify_active_focus_still_detects_lost_keyboard_focus() -> None:
    field = element(role="AXTextField", kind="textfield", label="Name", focused=True)
    executor, reader = executor_for({"h1": {"AXRole": "AXTextField", "AXTitle": "Name", "AXEnabled": True},
                                     "app7": {"AXFocusedUIElement": "h2"}})

    result = executor._verify_active_focus(snapshot(field), 'type "x"')

    assert result.status == STALE and "lost keyboard focus" in result.detail
    assert [handle for handle, _ in reader.ax.reads].count("h1") == 1


def test_verify_active_focus_still_refuses_a_disabled_focused_element() -> None:
    field = element(role="AXTextField", kind="textfield", label="Name", focused=True)
    executor, _ = executor_for({"h1": {"AXRole": "AXTextField", "AXTitle": "Name",
                                       "AXEnabled": False, "AXFocused": True}})

    result = executor._verify_active_focus(snapshot(field), 'type "x"')

    assert result.status == FAILED and "disabled" in result.detail


def test_verify_active_focus_still_refuses_a_focused_element_that_became_secure() -> None:
    field = element(role="AXTextField", kind="textfield", label="Name", focused=True)
    executor, _ = executor_for({"h1": {"AXRole": "AXTextField", "AXTitle": "Name", "AXEnabled": True,
                                       "AXFocused": True, "AXSubrole": "AXSecureTextField"}})

    result = executor._verify_active_focus(snapshot(field), 'type "x"')

    assert result.status == STALE and "secure" in result.detail
