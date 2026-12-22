from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import preferences
from runtime import target as command_target
from tests.support.focus_batch import LeasedQuiet, foreground_setup, run_batch
from tests.support.focus_fakes import MUSIC, NOTES, FakeReader, Hands


@pytest.fixture(autouse=True)
def background(tmp_path) -> Iterator[None]:
    preferences.save(preferences.Preferences(background=True), str(tmp_path / "settings.json"))
    try:
        yield
    finally:
        preferences.reset()
        command_target.clear()


@pytest.fixture
def reader() -> FakeReader:
    reader = foreground_setup()
    reader.by_pid[int(MUSIC["pid"])] = {**MUSIC, "regular": True}
    reader.ax.nodes[f"app{MUSIC['pid']}"] = {"AXFocusedWindow": "player"}
    reader.ax.nodes["player"] = {"AXRole": "AXWindow", "AXWindowNumber": 78}
    return reader


@pytest.mark.parametrize("presses", [1, 2, 3])
def test_the_app_that_gets_the_front_back_after_a_batch_is_not_the_target(reader: FakeReader, presses: int) -> None:
    outcome, _results = run_batch(LeasedQuiet(reader, Hands()), ["press #1"] * presses)

    assert outcome == "done" and reader.actual_front()["pid"] == MUSIC["pid"]
    assert reader.front()["pid"] == NOTES["pid"]
    assert command_target.current().pid == NOTES["pid"]


def test_the_app_that_gets_the_front_back_between_two_lines_is_not_the_target(reader: FakeReader) -> None:
    instance = LeasedQuiet(reader, Hands())
    read: list[int] = []

    def let_the_borrow_expire(index: int) -> None:
        if index == 3:
            instance.scheduler.advance(5.0)
            read.append(reader.front()["pid"])

    run_batch(instance, ["press #1"] * 3, before=let_the_borrow_expire)

    assert reader.actual_front()["pid"] == MUSIC["pid"] and read == [NOTES["pid"]]
