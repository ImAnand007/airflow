from __future__ import annotations

from runtime.actions import parse_line
from runtime.executor import DONE, FAILED
from tests.support.keyfakes import Keyboard, LiveReader, button, snapshot


def test_the_way_the_refusal_names_reaches_a_page_that_reads_keys() -> None:
    reader = LiveReader()
    reader.ax.focus = "play"
    reader.ax.says("play", AXRole="AXButton", AXTitle="Play")
    keys = Keyboard(reader)
    page = snapshot(button(1, "Play", "play"))

    refused = keys.run(parse_line('type "a"'), page, "en")
    sent = keys.run(parse_line("key a"), page, "en")

    assert refused.status == FAILED and "one key line for each character" in refused.detail
    assert sent.status == DONE and keys.pressed == ["a"]
