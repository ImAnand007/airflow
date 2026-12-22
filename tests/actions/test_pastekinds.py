from __future__ import annotations

import pytest

from runtime.actions import parse_line
from runtime.executor import DONE, FAILED
from runtime.host.clipboard import MacClipboard
from tests.support.keyfakes import Keyboard, LiveReader, clipboard, field, snapshot

TEXT = "public.utf8-plain-text"


class TypedBoard:
    def __init__(self, *types: str) -> None:
        self._types = types

    def types(self) -> tuple[str, ...]:
        return self._types


class BrokenBoard:
    def types(self) -> tuple[str, ...]:
        raise RuntimeError("no pasteboard")


def focused_message() -> tuple[Keyboard, LiveReader]:
    reader = LiveReader()
    reader.ax.focus = "field"
    reader.ax.says("field", AXRole="AXTextField", AXTitle="Message", AXFocused=True)

    return Keyboard(reader), reader


def test_a_picture_on_the_clipboard_is_pasted() -> None:
    keys, _ = focused_message()

    with clipboard(holds_file=True):
        result = keys.run(parse_line("paste"), snapshot(field(label="Message", focused=True)), "en")

    assert result.status == DONE and keys.pressed == ["cmd+v"]
    assert result.detail == 'pasted into AXTextField "Message": a file or a picture, not a text'


def test_an_empty_clipboard_is_still_not_pasted() -> None:
    keys, _ = focused_message()

    with clipboard():
        result = keys.run(parse_line("paste"), snapshot(field(label="Message", focused=True)), "en")

    assert result.status == FAILED and result.detail == "the clipboard is empty"
    assert keys.pressed == []


@pytest.mark.parametrize(("board", "holds_more"), [
    (TypedBoard("public.tiff"), True),
    (TypedBoard("public.file-url", TEXT), True),
    (TypedBoard(TEXT, "public.html"), False),
    (TypedBoard(), False),
    (BrokenBoard(), False),
])
def test_the_clipboard_tells_a_file_or_a_picture_from_a_text(
        board: TypedBoard | BrokenBoard, holds_more: bool) -> None:
    assert MacClipboard(board).holds_more_than_text() is holds_more
