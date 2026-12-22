from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.desktopstate.guard import record_revision
from runtime.snapshot import Element
from tests.vision.test_repaint import APP, Board


@pytest.mark.parametrize(("value", "runs"), [("See you at nine", True), ("See you", False)])
def test_enter_sends_a_message_of_a_page_that_never_rests_once_the_whole_text_is_there(value: str, runs: bool) -> None:
    board = Board()
    message = Element(3, "AXTextArea", "textarea", "Message Ana", frame=[20.0, 5.0, 8.0, 8.0], handle="message",
                      focused=True, in_web=True, value=value)
    now = replace(board.read(), elements=[message])
    record_revision(now, board.cache.watch(APP["pid"]))
    board.turn.after_step(Action("type", text="See you at nine"), now, now)
    board.factory.watches[-1].changed_regions.add((20.0, 5.0, 8.0, 8.0))

    assert (board.turn.confirmed(Action("key", text="enter"), now, None, lambda: now) is not None) is runs
