from __future__ import annotations

from dataclasses import replace

import pytest

from runtime import keys
from runtime.actions import parse_line
from runtime.executor import DONE, FAILED
from runtime.layout import KEYCODES
from runtime.snapshot import Element
from tests.actions.test_controlactions import APP, RecordingExecutor, element, snapshot
from tests.actions.test_layoutkeys import Keyboard, keyboard as keyboard
from tests.actions.test_valuecontrol import ValueReader, whole

TAB, ENTER = KEYCODES["tab"], KEYCODES["enter"]
EDITOR, MESSAGING = APP["bundle_id"], "com.apple.MobileSMS"
PAGE = r'type #1 "<h1>Fish facts</h1>\n<ul>\n</ul>"'
BODY = {"AXRole": "AXTextArea", "AXTitle": "Body", "AXFocused": True}


def editor(**fields: object) -> Element:
    return element(1, "Body", "AXTextArea", "textarea", focused=True, **fields)


class Front(ValueReader):
    def __init__(self, bundle_id: str) -> None:
        super().__init__({"h1": dict(BODY)}, whole)
        self.app = {**APP, "bundle_id": bundle_id}

    def front(self) -> dict[str, object]:
        return dict(self.app)


def executor(bundle_id: str = EDITOR) -> RecordingExecutor:
    return RecordingExecutor(Front(bundle_id))


def test_a_document_takes_a_text_of_several_lines_in_one_line() -> None:
    writer = executor()

    result = writer.run(parse_line(PAGE), snapshot(editor()), "en")

    assert result.status == DONE
    assert writer.typed == ["<h1>Fish facts</h1>\n<ul>\n</ul>"]


@pytest.mark.parametrize("bundle_id, body", [(EDITOR, editor(in_web=True)), (MESSAGING, editor())])
@pytest.mark.parametrize("text", [r"Hello\nBye", r"Name\tPrice"])
def test_a_text_is_not_typed_in_lines_where_enter_would_send_it(bundle_id: str, body: Element, text: str) -> None:
    writer = executor(bundle_id)
    send = Element(2, "AXButton", "button", "Send", handle="send", in_web=body.in_web)
    screen = replace(snapshot(body), app=writer.reader.front(), elements=[body, send])

    result = writer.run(parse_line(f'type #1 "{text}"'), screen, "en")

    assert result.status == FAILED and "copy" in result.detail and "paste" in result.detail
    assert writer.typed == [] and writer.clicks == [] and writer.reader.ax.sets == []


def test_a_text_of_one_line_is_still_typed_where_enter_would_send_it() -> None:
    writer = executor()

    result = writer.run(parse_line('type #1 "Hello"'), snapshot(editor(in_web=True)), "en")

    assert result.status == DONE and writer.typed == ["Hello"]


@pytest.mark.parametrize("chunk, pressed", [
    (1, ["T", "e", "a", TAB, "3", ENTER, "M", "i", "l", "k"]),
    (16, ["Tea", TAB, "3", ENTER, "Milk"]),
])
def test_line_breaks_and_tabs_are_pressed_as_the_keys_that_move_through_a_table(
        keyboard: Keyboard, chunk: int, pressed: list[str | int]) -> None:
    keyboard.mapping.clear()

    assert keys.type_text("Tea\t3\nMilk", chunk=chunk, delay=0.0)

    assert [event.text or event.code for _, event in keyboard.posted if event.down] == pressed
