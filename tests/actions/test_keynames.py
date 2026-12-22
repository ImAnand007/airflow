from __future__ import annotations

import pytest

from runtime import keys
from runtime.actions import parse_line
from runtime.layout import KEYCODES, Stroke

US = {**{name: Stroke(code, ()) for name, code in KEYCODES.items() if len(name) == 1},
      "+": Stroke(KEYCODES["="], ("shift",))}


@pytest.mark.parametrize(("line", "combo"), [
    ("key cmd++", "cmd+plus"), ("key cmd + +", "cmd+plus"), ("key +", "plus"), ("key cmd+plus", "cmd+plus"),
    ("key cmd+a", "cmd+a"), ("key ++enter++", "++enter++")])
def test_a_plus_that_is_the_key_itself_is_spelled_out(line: str, combo: str) -> None:
    assert parse_line(line).text == combo


@pytest.mark.parametrize("hardware", [False, True])
@pytest.mark.parametrize(("combo", "stroke"), [
    ("cmd+plus", Stroke(KEYCODES["="], ("cmd", "shift"))), ("cmd+equal", Stroke(KEYCODES["="], ("cmd",))),
    ("cmd+minus", Stroke(KEYCODES["-"], ("cmd",))), ("cmd+comma", Stroke(KEYCODES[","], ("cmd",)))])
def test_a_key_may_be_written_by_the_name_of_its_character(combo: str, stroke: Stroke, hardware: bool) -> None:
    assert keys.resolve_combo(combo, hardware, US.get) == stroke


def test_a_character_no_key_has_is_still_refused() -> None:
    with pytest.raises(keys.KeyError_):
        keys.resolve_combo("cmd+plus", False, {}.get)
