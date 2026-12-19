from __future__ import annotations

from collections.abc import Iterator

import pytest
from tests.support.clipboard_guard import ClipboardGuard

from runtime import copyguard, host
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, REFUSED, Executor
from runtime.safety import Risk

APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1, "path": "/Applications/Notes.app"}
TERMINAL = {"name": "Terminal", "bundle_id": "com.apple.Terminal", "pid": 1,
            "path": "/System/Applications/Utilities/Terminal.app"}


class FakeHost:
    def __init__(self, clipboard: ClipboardGuard, state: dict[str, object]) -> None:
        self.clipboard = clipboard
        self.state = state
        self.guards = self

    def secure_input_active(self) -> bool:
        return bool(self.state["secure"])


class FakeAX:
    def __init__(self, nodes: dict[str, dict[str, object]]) -> None:
        self.nodes = nodes

    def attr_raw(self, handle: object, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle: object, name: str, value: object) -> int:
        return 0

    def app_element(self, pid: int) -> str:
        return f"app{pid}"


class FakeReader:
    def __init__(self, nodes: dict[str, dict[str, object]], app: dict[str, object] = APP) -> None:
        self.ax = FakeAX(nodes)
        self.app = app

    def front(self) -> dict[str, object]:
        return dict(self.app)

    def actual_front(self) -> dict[str, object]:
        return dict(self.app)


class Confirmer:
    def __init__(self, answer: bool) -> None:
        self.answer = answer
        self.questions: list[Risk] = []

    def ask(self, question: str, risk: Risk, lang_code: str) -> bool:
        self.questions.append(risk)
        return self.answer


class RecordingExecutor(Executor):
    def __init__(self, reader: FakeReader, confirmer: Confirmer) -> None:
        super().__init__(reader, confirmer)
        self.presses: list[str] = []

    def _press(self, combo: str) -> bool:
        self.presses.append(combo)
        return True


@pytest.fixture
def state() -> Iterator[dict[str, object]]:
    clipboard = ClipboardGuard()
    clipboard.set("hola")
    flags: dict[str, object] = {"secure": False}
    host.set_host(FakeHost(clipboard, flags))
    try:
        yield flags
    finally:
        command_target.clear()
        host.set_host(None)


def focused_nodes(label: str, role: str = "AXMenuItem") -> dict[str, dict[str, object]]:
    return {
        "app1": {"AXFocusedUIElement": "focused"},
        "focused": {"AXRole": role, "AXTitle": label, "AXEnabled": True},
    }


def snapshot(*elements: Element, app: dict[str, object] = APP) -> Snapshot:
    return Snapshot(app=dict(app), elements=list(elements))


def test_space_on_a_live_focused_paste_item_under_secure_input_asks_credentials(
        state: dict[str, object]) -> None:
    state["secure"] = True
    confirmer = Confirmer(answer=False)
    executor = RecordingExecutor(FakeReader(focused_nodes("Paste")), confirmer)

    result = executor.run(parse_line("key space"), snapshot(), "en")

    assert (result.status, result.risk) == (REFUSED, "credentials")
    assert [risk.kind for risk in confirmer.questions] == ["credentials"]
    assert executor.presses == []


def test_space_on_a_live_focused_paste_item_in_a_terminal_asks_terminal(
        state: dict[str, object]) -> None:
    confirmer = Confirmer(answer=False)
    executor = RecordingExecutor(FakeReader(focused_nodes("Paste"), TERMINAL), confirmer)

    result = executor.run(parse_line("key space"), snapshot(app=TERMINAL), "en")

    assert (result.status, result.risk) == (REFUSED, "terminal")
    assert [risk.kind for risk in confirmer.questions] == ["terminal"]
    assert executor.presses == []


def test_space_on_a_live_focused_copy_item_refuses_secure_input(
        state: dict[str, object]) -> None:
    state["secure"] = True
    confirmer = Confirmer(answer=True)
    executor = RecordingExecutor(FakeReader(focused_nodes("Copy")), confirmer)

    result = executor.run(parse_line("key space"), snapshot(), "en")

    assert (result.status, result.detail) == (FAILED, copyguard.COPY_REFUSAL)
    assert confirmer.questions == []
    assert executor.presses == []


def test_space_in_a_live_focused_plain_text_field_is_typed_without_confirmation(
        state: dict[str, object]) -> None:
    confirmer = Confirmer(answer=True)
    reader = FakeReader(focused_nodes("Body", role="AXTextField"))
    executor = RecordingExecutor(reader, confirmer)

    result = executor.run(parse_line("key space"), snapshot(), "en")

    assert (result.status, executor.presses) == (DONE, ["space"])
    assert confirmer.questions == []


@pytest.mark.parametrize("combo", ["+return", "++enter++", "return+", "+space"])
def test_normalized_activation_keys_on_a_live_focused_paste_item_ask_about_secure_input(
        state: dict[str, object], combo: str) -> None:
    state["secure"] = True
    confirmer = Confirmer(answer=False)
    executor = RecordingExecutor(FakeReader(focused_nodes("Paste")), confirmer)

    result = executor.run(parse_line(f"key {combo}"), snapshot(), "en")

    assert (result.status, result.risk) == (REFUSED, "credentials")
    assert [risk.kind for risk in confirmer.questions] == ["credentials"]
    assert executor.presses == []


@pytest.mark.parametrize("combo", ["+return", "++enter++", "return+", "+space"])
@pytest.mark.parametrize("label", ["Copy", "Cut"])
def test_normalized_activation_keys_on_a_live_focused_copy_or_cut_item_refuse_secure_input(
        state: dict[str, object], combo: str, label: str) -> None:
    state["secure"] = True
    confirmer = Confirmer(answer=True)
    executor = RecordingExecutor(FakeReader(focused_nodes(label)), confirmer)

    result = executor.run(parse_line(f"key {combo}"), snapshot(), "en")

    assert (result.status, result.detail) == (FAILED, copyguard.COPY_REFUSAL)
    assert confirmer.questions == []
    assert executor.presses == []
