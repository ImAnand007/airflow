from __future__ import annotations

import pytest

from runtime.actions import parse_line
from runtime.executor import DONE
from tests.support.keyfakes import Keyboard, LiveAX, LiveReader, field, snapshot

OLD, NEW = "Default text", "Hola Airflow"


class SlowField(LiveAX):
    """A field that goes on showing its old text for some reads after the keys reached it."""

    def __init__(self, reads_until_shown: int) -> None:
        super().__init__()
        self.reads_left, self.is_typed_in = reads_until_shown, False
        self.focus = "field"
        self.says("field", AXRole="AXTextField", AXTitle="Buscar", AXValue=OLD, AXEnabled=True)

    def attr_raw(self, handle: object, name: str) -> object:
        if name == "AXValue" and self.is_typed_in:
            self.reads_left -= 1
            return OLD if self.reads_left >= 0 else NEW

        return super().attr_raw(handle, name)


class Typist(Keyboard):
    def _type_text(self, text: str) -> bool:
        self.reader.ax.is_typed_in = True
        return super()._type_text(text)


@pytest.mark.parametrize(("reads_until_shown", "held"), [(0, NEW), (3, NEW), (10_000, OLD)])
def test_what_was_typed_is_read_back_once_the_app_had_time_to_show_it(
        reads_until_shown: int, held: str) -> None:
    reader = LiveReader()
    reader.ax = SlowField(reads_until_shown)

    result = Typist(reader).run(parse_line(f'type "{NEW}"'), snapshot(field(value=OLD, focused=True)), "es")

    assert result.status == DONE and result.detail == f'the focused field now holds "{held}"'
