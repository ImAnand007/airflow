from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from runtime import keys, preferences
from runtime import target as command_target
from runtime.actions import Action, parse_line
from runtime.axtree import Snapshot
from runtime.executor import DONE, Executor, Result
from runtime.pointwords import Under
from runtime.safety import AllowAll
from tests.actions.test_background import (
    FINDER,
    MUSIC,
    NOTES,
    FakeReader,
    Hands,
    element,
    live_nodes,
    pin,
    snapshot,
)


class ValidationSwitchExecutor(Executor):
    def __init__(self, reader: FakeReader, hands: Hands, third_app: dict[str, object] | None) -> None:
        super().__init__(reader, AllowAll(), read_point=empty_point_reading, input_device=hands)
        self._background_pointer = hands
        self.third_app = third_app
        self.guard_results: list[Result | None] = []
        self.front_after_validation: dict[str, object] | None = None
        self._has_guard_passed = False
        self._has_switched = False

    @staticmethod
    def _secure() -> bool:
        return False

    def _pointer_allowed(self, line: str) -> Result | None:
        result = super()._pointer_allowed(line)
        self.guard_results.append(result)
        self._has_guard_passed = result is None

        return result

    def _front_same(self, snap: Snapshot | None) -> bool:
        same = super()._front_same(snap)
        if not same or not self._has_guard_passed or self._has_switched:
            return same

        self._has_switched = True
        if self.third_app is not None:
            self.reader.ax.front_pid = int(self.third_app["pid"])
        self.front_after_validation = command_target.actual_front(self.reader)

        return same


def empty_point_reading(_reader: object, _pid: int | None, _x: float, _y: float) -> Under:
    return Under(readable=True, inside=True, words="", name="")


@pytest.fixture
def background(tmp_path: Path) -> Iterator[None]:
    command_target.clear()
    preferences.save(preferences.Preferences(background=True), path=str(tmp_path / "settings.json"))
    try:
        yield
    finally:
        command_target.clear()
        keys.acting_on(None)
        preferences.reset()


def background_reader() -> FakeReader:
    reader = FakeReader(other=MUSIC, running=[FINDER])
    pin(reader)

    return reader


def action_case(reader: FakeReader, action_name: str) -> tuple[Action, Snapshot]:
    if action_name == "double_click":
        reader.ax.nodes.update({"row": {"AXRole": "AXRow", "AXTitle": "informe.pdf",
                                         "AXFrame": [100.0, 100.0, 300.0, 20.0]},
                                "win": {"AXRole": "AXWindow"}})
        row = element(handle="row", role="AXRow", kind="row", label="informe.pdf",
                      frame=(100.0, 100.0, 300.0, 20.0))

        return parse_line("open #1"), snapshot(NOTES, row)

    reader.ax.nodes.update(live_nodes())
    button = element()

    return parse_line("press #1 20 10"), snapshot(NOTES, button)


@pytest.mark.parametrize("action_name", ["double_click", "point"])
def test_pinned_target_switched_to_a_third_app_during_validation_is_not_clicked(
    background: None, action_name: str
) -> None:
    reader = background_reader()
    hands = Hands()
    executor = ValidationSwitchExecutor(reader, hands, FINDER)
    action, screen = action_case(reader, action_name)

    result = executor.run(action, screen, "en")

    assert executor.guard_results == [None]
    assert executor.front_after_validation is not None
    assert executor.front_after_validation["pid"] == FINDER["pid"]
    assert result.status != DONE
    assert hands.clicks == []
    assert reader.ax.front_pid == FINDER["pid"]


@pytest.mark.parametrize("action_name", ["double_click", "point"])
def test_pinned_target_foregrounded_for_the_action_is_clicked_without_a_switch(
    background: None, action_name: str
) -> None:
    reader = background_reader()
    hands = Hands()
    executor = ValidationSwitchExecutor(reader, hands, None)
    action, screen = action_case(reader, action_name)

    result = executor.run(action, screen, "en")

    assert executor.guard_results == [None]
    assert executor.front_after_validation is not None
    assert executor.front_after_validation["pid"] == NOTES["pid"]
    assert result.status == DONE
    assert len(hands.clicks) == 1
    assert hands.clicks[0][2] == (2 if action_name == "double_click" else 1)
    assert reader.ax.front_pid == MUSIC["pid"]
