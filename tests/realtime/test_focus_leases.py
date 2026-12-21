from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace

import pytest

from runtime import preferences
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.guide import gate
from runtime.realtime.agent import LiveAgent, LiveDeps
from runtime.realtime.batches import BatchGuards, LineBatch
from runtime.realtime.build import _run
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeAudioOut, FakeBackend
from runtime.realtime.perception import LiveObservation
from runtime.realtime.schema import RealtimeEvent
from tests.support.focus_batch import (
    IdleTask,
    LeasedQuiet,
    LeasedScreen,
    foreground_setup,
    front_requests,
    make_reader,
    production_snapshot,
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


def tool_call(tool: str, arguments: dict, call_id: str) -> RealtimeEvent:
    return RealtimeEvent(kind=EventKind.TOOL_CALL, call_id=call_id, tool=tool, arguments=arguments)


def run_agent(parts: Parts, events: list[RealtimeEvent], read_screen) -> list[tuple[str, str]]:
    observation = LiveObservation(LeasedScreen(), parts.stop_flag.is_set)
    backend = FakeBackend(events)
    deps = LiveDeps(read_screen=read_screen, take_picture=lambda: None, run=_run(parts, read_screen, observation),
                   judge=None, show=lambda _text: None, mark=lambda _lines: None, task=IdleTask(),
                   is_guided=lambda: False, audio_out=FakeAudioOut(), stop_flag=parts.stop_flag,
                   observation=observation)
    agent = LiveAgent(backend, deps)
    try:
        agent.step(0.0)
    finally:
        agent.close_observation()
    return backend.answers


def test_a_production_live_batch_pins_a_missing_target_and_releases_it() -> None:
    reader = foreground_setup()
    command_target.clear()
    reader.ax.front_pid = int(NOTES["pid"])
    executor = LeasedQuiet(reader, Hands())
    run = _run(Parts(executor, reader), snapshot)
    seen = []
    guards = BatchGuards(is_stopped=executor.stop.is_set, is_guided=lambda: False)

    def perform(raw: str, action) -> object:
        result = run(action)
        seen.append(command_target.current())
        return result

    outcome = LineBatch(parse_line, perform, guards).run(["press #1"])

    assert outcome.result == "done"
    assert seen[0] is not None and seen[0].pid == NOTES["pid"]
    assert command_target.current() is None


def test_a_production_live_batch_keeps_a_target_pin_it_did_not_create() -> None:
    reader = foreground_setup()
    hands = Hands()
    executor = LeasedQuiet(reader, hands)
    run = _run(Parts(executor, reader), snapshot)
    guards = BatchGuards(is_stopped=executor.stop.is_set, is_guided=lambda: False)

    outcome = LineBatch(parse_line, lambda _raw, action: run(action), guards).run(["press #1"] * 2)

    assert outcome.result == "done" and hands.clicks == [(120.0, 110.0)] * 2
    assert command_target.current() is not None and command_target.current().pid == NOTES["pid"]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]


def test_a_production_reference_batch_leases_and_rebinds_observation_for_compatible_targets() -> None:
    reader = foreground_setup()
    hands = Hands()
    executor = LeasedQuiet(reader, hands)
    parts = Parts(executor, reader)
    events = [tool_call("find", {"target": "Archivo"}, "find"),
              tool_call("act", {"lines": ["press @t1", 'press @"Archivo"']}, "act")]

    answers = run_agent(parts, events, lambda: production_snapshot())

    assert answers == [("find", "t1"), ("act", "done")]
    assert len(hands.clicks) == 2 and reader.ax.front_pid == MUSIC["pid"]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]


def test_a_production_live_batch_never_reuses_an_expired_reference() -> None:
    reader = foreground_setup()
    hands = Hands()
    executor = LeasedQuiet(reader, hands)
    parts = Parts(executor, reader)
    events = [tool_call("find", {"target": "Archivo"}, "find"),
              tool_call("act", {"lines": ["press @t1", "press @t1"]}, "act")]

    answers = run_agent(parts, events, lambda: production_snapshot())

    assert answers == [("find", "t1"), ("act", "failed")]
    assert len(hands.clicks) == 1 and reader.ax.front_pid == MUSIC["pid"]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]


def test_a_production_live_batch_keeps_the_observation_guard_for_raw_numeric_ids() -> None:
    reader = foreground_setup()
    hands = Hands()
    executor = LeasedQuiet(reader, hands)
    parts = Parts(executor, reader)
    events = [tool_call("find", {"target": "Archivo"}, "find"),
              tool_call("act", {"lines": ["press #1", "press #1"]}, "act")]

    answers = run_agent(parts, events, lambda: production_snapshot())

    assert answers[0] == ("find", "t1") and answers[1][0] == "act"
    assert answers[1][1].startswith("failed: ") and len(hands.clicks) == 1
    assert reader.ax.front_pid == MUSIC["pid"]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]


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
