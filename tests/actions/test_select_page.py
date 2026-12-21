from __future__ import annotations

from dataclasses import replace

from runtime.actions import parse_line
from runtime.executor import FAILED

from tests.support.keyfakes import Keyboard, LiveReader, field, snapshot


def test_a_selection_with_no_element_says_page_words_are_taken_with_copy():
    reader = LiveReader()
    reader.ax.focus = "field"
    reader.ax.says("field", AXRole="AXTextField", AXTitle="Buscar", AXValue="")
    keys = Keyboard(reader)
    window = replace(snapshot(field(handle="field", focused=True)), texts=["Augusta Ada King was born in 1815"])

    result = keys.run(parse_line('select_text "Augusta Ada King"'), window, "es")

    assert result.status == FAILED
    assert "on the page, not in a field" in result.detail
    assert 'copy "Augusta Ada King"' in result.detail
