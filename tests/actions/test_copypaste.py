from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace

import pytest

from runtime import host
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, Executor
from runtime.safety import ActionPolicy, AllowAll


APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1}


class FakeClipboard:
    def __init__(self) -> None:
        self.text = ""
        self.copies: list[str] = []
        self.revision = 0

    def get(self) -> str:
        return self.text

    def set(self, text: str) -> bool:
        self.text = text
        self.revision += 1
        return True

    def change_count(self) -> int:
        return self.revision

    def copy(self) -> None:
        """What the app puts on the pasteboard when its copy shortcut is pressed."""
        if not self.copies:
            return
        self.text = self.copies.pop(0)
        self.revision += 1


class FakeGuards:
    def secure_input_active(self) -> bool:
        return False


class FakeAX:
    def __init__(self, focused: Element | None) -> None:
        self.focused = focused

    def app_element(self, pid: int) -> str:
        return f"app{pid}"

    def attr_raw(self, handle: object, name: str) -> object:
        if name != "AXFocusedUIElement" or self.focused is None:
            return None

        return self.focused.handle

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
        if self.focused is None or handle != self.focused.handle:
            return {}

        return {"AXRole": self.focused.role, "AXTitle": self.focused.label,
                "AXEnabled": True, "AXFocused": True}

    def set_attr(self, handle: object, name: str, value: object) -> int:
        return 0


class FakeReader:
    def __init__(self, focused: Element | None = None) -> None:
        self.ax = FakeAX(focused)

    def front(self) -> dict[str, object]:
        return dict(APP)


class PressingExecutor(Executor):
    def __init__(self, reader: FakeReader, confirmer: ActionPolicy | None = None) -> None:
        super().__init__(reader, confirmer)
        self.presses: list[str] = []

    def _press(self, combo: str) -> bool:
        self.presses.append(combo)
        host.current().clipboard.copy()
        return True


def field() -> Element:
    return Element(id=1, role="AXTextField", kind="textfield", label="Message", handle="field",
                   focused=True)


def screen(*elements: Element) -> Snapshot:
    return Snapshot(app=dict(APP), elements=list(elements))


@pytest.fixture
def board() -> Iterator[FakeClipboard]:
    clipboard = FakeClipboard()
    host.set_host(SimpleNamespace(clipboard=clipboard, guards=FakeGuards()))
    try:
        yield clipboard
    finally:
        command_target.clear()
        host.set_host(None)


def test_a_copy_with_a_selection_reports_the_length_and_the_first_words(board: FakeClipboard) -> None:
    board.text, board.copies = "before", ["hola mundo"]
    executor = PressingExecutor(FakeReader())

    result = executor.run(parse_line("copy"), screen(), "en")

    assert (result.status, result.detail) == (DONE, '10 characters on the clipboard: "hola mundo"')
    assert executor.presses == ["cmd+c"]


def test_a_copy_of_text_already_on_the_clipboard_still_reports_it(board: FakeClipboard) -> None:
    board.text, board.copies = "hola", ["hola"]
    executor = PressingExecutor(FakeReader())

    result = executor.run(parse_line("copy"), screen(), "en")

    assert (result.status, result.detail) == (DONE, '4 characters on the clipboard: "hola"')
    assert executor.presses == ["cmd+c"]


def test_a_copy_with_nothing_selected_fails_and_names_the_ways_to_take_the_text(board: FakeClipboard) -> None:
    board.text = "before"
    executor = PressingExecutor(FakeReader())

    result = executor.run(parse_line("copy"), screen(), "en")

    assert result.status == FAILED
    assert "nothing was selected" in result.detail
    assert 'copy "the text"' in result.detail
    assert "select_text" in result.detail and "copy_page" in result.detail
    assert executor.presses == ["cmd+c"]


def test_a_paste_reports_the_focused_field_and_the_first_words(board: FakeClipboard) -> None:
    board.text = "hola mundo"
    target = field()
    executor = PressingExecutor(FakeReader(target))

    result = executor.run(parse_line("paste"), screen(target), "en")

    assert (result.status, result.detail) == (
        DONE, 'pasted 10 characters into AXTextField "Message": "hola mundo"')
    assert executor.presses == ["cmd+v"]


def test_a_paste_without_a_focused_field_fails_and_names_the_way_to_get_one(board: FakeClipboard) -> None:
    board.text = "hola"
    executor = PressingExecutor(FakeReader())

    result = executor.run(parse_line("paste"), screen(), "en")

    assert result.status == FAILED
    assert "no focused field" in result.detail and "paste #N" in result.detail
    assert executor.presses == []


def test_a_paste_into_a_secure_field_does_not_echo_the_text(board: FakeClipboard) -> None:
    board.text = "hunter2"
    target = Element(id=1, role="AXTextField", kind="securefield", label="Password", handle="field",
                     secure=True, focused=True)
    executor = PressingExecutor(FakeReader(target), AllowAll())

    result = executor.run(parse_line("paste"), screen(target), "en")

    assert (result.status, result.detail) == (DONE, 'pasted into AXTextField "Password"')
    assert "hunter2" not in result.detail
