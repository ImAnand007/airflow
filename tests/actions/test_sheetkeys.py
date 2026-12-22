from __future__ import annotations

import pytest

from runtime import keys, livefield
from runtime.actions import parse_line
from runtime.executor import DONE, Executor
from runtime.host import events
from tests.support.keyfakes import Keyboard, LiveReader, field, snapshot


def test_a_table_waits_around_the_keys_that_change_cell_and_other_texts_do_not(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []
    monkeypatch.setattr(events, "send_key", lambda *_: None)
    monkeypatch.setattr(events, "pause", waits.append)

    keys.type_text("a\tb\nc", chunk=1, delay=0.0)
    in_a_table = [wait for wait in waits if wait > 0]
    waits.clear()
    keys.type_text("a\nb\nc", chunk=1, delay=0.0)

    assert in_a_table == [0.05] * 4 and not any(waits)


@pytest.mark.parametrize(("address", "chunk"), [("A1", 1), ("", livefield.TEXT_FIELD_CHUNK)])
def test_a_sheet_is_typed_in_key_by_key_and_a_field_in_pieces(address: str, chunk: int) -> None:
    reader = LiveReader()
    reader.ax.focus = "body"
    reader.ax.says("body", AXRole="AXTextArea", AXEnabled=True)
    chunks: list[int] = []

    class Typist(Keyboard):
        def _type_text(self, text: str) -> bool:
            chunks.append(livefield.typing_chunk(self))
            return True

    result = Typist(reader).run(parse_line('type "1250"'), snapshot(field(1, "", "box", value=address)), "es")

    assert result.status == DONE and chunks == [chunk]


@pytest.mark.parametrize(("address", "waits_around_a_line_break"), [("C2", [0.05] * 4), ("", [])])
def test_a_column_waits_around_the_enter_that_closes_each_cell_and_a_document_does_not(
        monkeypatch: pytest.MonkeyPatch, address: str, waits_around_a_line_break: list[float]) -> None:
    reader = LiveReader()
    reader.ax.focus = "body"
    reader.ax.says("body", AXRole="AXTextArea", AXEnabled=True)
    waits: list[float] = []
    monkeypatch.setattr(events, "send_key", lambda *_: None)
    monkeypatch.setattr(events, "pause", waits.append)

    class Typist(Keyboard):
        _type_text = Executor._type_text

    window = snapshot(field(1, "", "box", value=address))
    result = Typist(reader).run(parse_line(r'type "=B2*2\n=B3*2\n=B4*2"'), window, "es")

    assert result.status == DONE and [wait for wait in waits if wait >= 0.05] == waits_around_a_line_break
