from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace

import pytest

from runtime import preferences
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.guide import gate
from runtime.realtime.batches import BatchGuards, LineBatch
from runtime.realtime.build import _run
from tests.actions.test_focus_lease import (
    LeasedQuiet,
    foreground_setup,
    front_requests,
    make_reader,
    pin_notes,
    snapshot,
)
from tests.support.focus_fakes import MUSIC, NOTES, Hands


class Parts:
    def __init__(self, executor: LeasedQuiet, reader: object) -> None:
        self.reader = reader
        self.default_lang = "en"
        self.stop_flag = executor.stop
        self.events: list[tuple[str, dict[str, str]]] = []
        wrapped = gate.wrap(executor)
        self.live = SimpleNamespace(ex=wrapped, guide=gate.Guide(wrapped))

    def _emit(self, kind: str, data: dict[str, str]) -> None:
        self.events.append((kind, data))


@pytest.fixture(autouse=True)
def clean_state(tmp_path) -> Iterator[None]:
    command_target.clear()
    preferences.save(preferences.Preferences(background=True), str(tmp_path / "settings.json"))
    try:
        yield
    finally:
        preferences.reset()
        command_target.clear()


def test_the_production_live_run_pins_a_missing_target_before_executing() -> None:
    reader = make_reader()
    pin_notes(reader)
    command_target.clear()
    reader.ax.front_pid = int(NOTES["pid"])
    reader.ax.nodes["b"] = {"AXRole": "AXButton", "AXTitle": "Archivo"}
    executor = LeasedQuiet(reader, Hands())
    run = _run(Parts(executor, reader), snapshot)

    assert command_target.current() is None

    result = run(parse_line("press #1"))

    assert result.ok and command_target.current() is not None
    assert command_target.current().pid == NOTES["pid"]


def test_the_production_live_batch_leases_one_activation_and_handback() -> None:
    reader = foreground_setup()
    hands = Hands()
    executor = LeasedQuiet(reader, hands)
    run = _run(Parts(executor, reader), snapshot)
    guards = BatchGuards(is_stopped=executor.stop.is_set, is_guided=lambda: False)

    outcome = LineBatch(parse_line, lambda _raw, action: run(action), guards).run(["press #1"] * 4)

    assert outcome.result == "done" and outcome.executed == 4
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]
    assert reader.ax.front_pid == MUSIC["pid"]
