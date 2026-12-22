from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import preferences
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Snapshot
from runtime.liveapps import AX_INVALID_ELEMENT
from runtime.realtime.batches import BatchGuards, LineBatch
from runtime.realtime.build import _run
from tests.realtime.test_focus_leases import Parts
from tests.support.focus_batch import LeasedQuiet, foreground_setup
from tests.support.focus_fakes import MUSIC, NOTES, FakeReader, Hands


class QuittingNotes(LeasedQuiet):
    """Notes exits on the first key, which brings the person's Music to the front."""

    def _press(self, combo: str) -> bool:
        front = self.reader.actual_front()
        self.sent.append((combo, front["name"]))
        for handle in (f"app{NOTES['pid']}", "win"):
            self.reader.ax.nodes.pop(handle, None)
        self.reader.ax.last_error = AX_INVALID_ELEMENT
        self.reader.ax.front_pid = int(MUSIC["pid"])
        return True


@pytest.fixture(autouse=True)
def background(tmp_path) -> Iterator[None]:
    command_target.clear()
    preferences.save(preferences.Preferences(background=True), str(tmp_path / "settings.json"))
    try:
        yield
    finally:
        preferences.reset()
        command_target.clear()


@pytest.fixture
def reader() -> FakeReader:
    reader = foreground_setup()
    command_target.clear()
    reader.by_pid = {int(app["pid"]): {**app, "regular": True} for app in (NOTES, MUSIC)}
    reader.ax.nodes[f"app{NOTES['pid']}"]["AXRole"] = "AXApplication"
    reader.ax.nodes[f"app{MUSIC['pid']}"] = {"AXRole": "AXApplication", "AXFocusedWindow": "player"}
    reader.ax.nodes["player"] = {"AXRole": "AXWindow", "AXWindowNumber": 78}
    reader.ax.front_pid = int(NOTES["pid"])
    return reader


@pytest.mark.parametrize("lines", [["key cmd+w", "key cmd+q"], ["key cmd+q", "key enter"]])
def test_the_key_after_the_one_that_quit_the_app_is_not_sent_to_the_app_of_the_person(
        reader: FakeReader, lines: list[str]) -> None:
    executor = QuittingNotes(reader, Hands())
    run = _run(Parts(executor, reader), lambda: Snapshot(app=dict(reader.front())))
    guards = BatchGuards(is_stopped=executor.stop.is_set, is_guided=lambda: False)

    outcome = LineBatch(parse_line, lambda _raw, action: run(action), guards).run(lines)

    assert outcome.result.startswith("failed")
    assert executor.sent == [(lines[0].removeprefix("key "), "Notes")]
