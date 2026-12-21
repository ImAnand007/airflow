from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace

import pytest

from runtime import host
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, Executor
from runtime.safety import AllowAll


APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1}


class FakeClipboard:
    def __init__(self) -> None:
        self.revision = 1

    def get(self) -> str:
        return "hola"

    def set(self, text: str) -> bool:
        self.revision += 1
        return True

    def change_count(self) -> int:
        return self.revision


class FakeGuards:
    def secure_input_active(self) -> bool:
        return False


class FakeAX:
    def app_element(self, pid: int) -> str:
        return f"app{pid}"

    def attr_raw(self, handle: object, name: str) -> object:
        return None

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
        return {"AXRole": "AXTextField", "AXTitle": "Body", "AXEnabled": True, "AXFocused": True}

    def set_attr(self, handle: object, name: str, value: object) -> int:
        return 0


class FakeReader:
    def __init__(self) -> None:
        self.ax = FakeAX()

    def front(self) -> dict[str, object]:
        return dict(APP)


class ListeningExecutor(Executor):
    def __init__(self) -> None:
        super().__init__(FakeReader(), AllowAll())
        self.presses: list[str] = []
        self.typed: list[str] = []

    def _point_at(self, el, snap=None) -> bool:
        return True

    def _press(self, combo: str) -> bool:
        self.presses.append(combo)
        return True

    def _type_text(self, text: str) -> bool:
        self.typed.append(text)
        return True


def field() -> Element:
    return Element(id=1, role="AXTextField", kind="textfield", label="Body", handle="field")


def screen(dialog: str = "", scope: str = "") -> Snapshot:
    return Snapshot(app=dict(APP), window="Untitled", elements=[field()], dialog=dialog, scope=scope)


@pytest.fixture
def board() -> Iterator[None]:
    host.set_host(SimpleNamespace(clipboard=FakeClipboard(), guards=FakeGuards()))
    try:
        yield
    finally:
        command_target.clear()
        host.set_host(None)


@pytest.mark.parametrize("line", ['type #1 "hola"', "focus #1", "paste #1"])
def test_a_keyboard_verb_naming_an_element_behind_a_sheet_fails_and_names_it(board: None, line: str) -> None:
    executor = ListeningExecutor()

    result = executor.run(parse_line(line), screen(dialog="sheet"), "en")

    assert result.status == FAILED
    assert "sheet" in result.detail and "Untitled" in result.detail
    assert executor.presses == [] and executor.typed == []


@pytest.mark.parametrize("line", ['type #1 "hola"', "focus #1", "paste #1"])
def test_a_keyboard_verb_naming_an_element_inside_the_sheet_is_acted_on(board: None, line: str) -> None:
    executor = ListeningExecutor()

    result = executor.run(parse_line(line), screen(dialog="sheet", scope="sheet"), "en")

    assert result.status == DONE


def test_a_keyboard_verb_naming_an_element_in_a_dialog_window_is_acted_on(board: None) -> None:
    executor = ListeningExecutor()

    result = executor.run(parse_line('type #1 "hola"'), screen(dialog="dialog"), "en")

    assert result.status == DONE and executor.typed == ["hola"]


def test_a_keyboard_verb_is_acted_on_when_no_dialog_is_open(board: None) -> None:
    executor = ListeningExecutor()

    result = executor.run(parse_line('type #1 "hola"'), screen(), "en")

    assert result.status == DONE and executor.typed == ["hola"]
