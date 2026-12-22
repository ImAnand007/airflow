from __future__ import annotations

import pytest

from runtime import livefield
from runtime.actions import parse_line
from runtime.executor import DONE
from tests.support.keyfakes import Keyboard, LiveReader, row, snapshot


class SlowDialog(LiveReader):
    """A window whose path field takes the keyboard a few looks after the shortcut that opens it."""

    def __init__(self, looks: int) -> None:
        super().__init__()
        self.ax.focus = "row"
        self.ax.says("row", AXRole="AXRow", AXTitle="documento.txt", AXEnabled=True)
        self.ax.says("path", AXRole="AXTextField", AXEnabled=True)
        self.looks, self.is_opening = looks, False
        asked = self.ax.attr_raw

        def attr_raw(handle: object, name: str) -> object:
            if name == "AXFocusedUIElement" and self.is_opening:
                self.looks -= 1
                self.ax.focus = "path" if self.looks <= 0 else "row"
            return asked(handle, name)

        self.ax.attr_raw = attr_raw


def test_a_text_waits_for_the_field_a_shortcut_brings_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(livefield, "POLL_IN_SECONDS", 0.0)
    reader = SlowDialog(looks=40)
    taken: list[object] = []

    class Hands(Keyboard):
        def _type_text(self, text: str) -> bool:
            taken.append(self.reader.ax.focus)
            return True

    keys = Hands(reader)
    keys.run(parse_line("key cmd+shift+g"), snapshot(row()), "en")
    reader.is_opening = True
    result = keys.run(parse_line('type "~/Movies"'), snapshot(row()), "en")

    assert result.status == DONE, result.detail
    assert taken == ["path"]


def test_a_text_is_not_sent_to_a_secret_field_a_shortcut_brings_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(livefield, "LONGEST_FIELD_AFTER_A_COMBO_IN_SECONDS", 0.0)
    reader = SlowDialog(looks=0)
    reader.ax.says("path", AXRole="AXTextField", AXSubrole="AXSecureTextField", AXEnabled=True)
    keys = Keyboard(reader)
    keys.run(parse_line("key cmd+shift+g"), snapshot(row()), "en")
    reader.is_opening = True

    assert keys.run(parse_line('type "~/Movies"'), snapshot(row()), "en").status != DONE
