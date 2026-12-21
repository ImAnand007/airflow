from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

import pytest

from runtime import preferences
from runtime.guide import gate
from runtime.realtime import lines
from runtime.realtime.agent import LiveAgent
from runtime.realtime.build import _mark
from runtime.realtime.enums import EventKind
from runtime.realtime.schema import RealtimeEvent
from runtime.result import FAILED, Result
from tests.realtime.scene import Scene
from tests.realtime.test_build_guide import FakeParts, screen
from tests.support.live_fakes import FakeExecutor


def tool_call(tool: str, arguments: dict, call_id: str = "c1") -> RealtimeEvent:
    return RealtimeEvent(kind=EventKind.TOOL_CALL, call_id=call_id, tool=tool, arguments=arguments)


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


def test_mark_does_not_run_a_non_annotation_line() -> None:
    scene = Scene([tool_call("mark", {"lines": ["press #1"]})])

    scene.agent().step(0.0)

    assert scene.marked == []
    assert scene.backend.answers[0][0] == "c1"
    assert scene.backend.answers[0][1].startswith("failed: ")


def test_mark_stops_when_a_mark_result_fails() -> None:
    scene = Scene([tool_call("mark", {"lines": ["draw circle #4", 'note "later"']})])

    def mark(raw_lines: Sequence[str]) -> Result:
        scene.marked.append(list(raw_lines))
        return Result(FAILED, " ".join(raw_lines), "boom")

    agent = LiveAgent(scene.backend, replace(scene.deps(), mark=mark))

    agent.step(0.0)

    assert scene.marked == [["draw circle #4"]]
    assert scene.backend.answers == [("c1", "failed: boom")]


def test_real_mark_returns_an_executor_failure() -> None:
    raw = FakeExecutor(statuses={"draw circle #4": FAILED})
    parts = FakeParts(gate.wrap(raw))
    mark = _mark(parts, screen)

    result = mark(["draw circle #4"])

    assert result is not None and result.status == FAILED
    assert raw.ran == ["draw circle #4"]


def test_real_mark_stops_at_the_first_failure() -> None:
    raw = FakeExecutor(statuses={"draw circle #4": FAILED})
    parts = FakeParts(gate.wrap(raw))
    mark = _mark(parts, screen)

    result = mark(["draw circle #4", 'note "later"'])

    assert result is not None and not result.ok
    assert raw.ran == ["draw circle #4"]


def test_real_mark_refuses_non_annotation_lines() -> None:
    raw = FakeExecutor()
    parts = FakeParts(gate.wrap(raw))
    mark = _mark(parts, screen)

    result = mark(["press #1"])

    assert result is not None and not result.ok
    assert raw.ran == []


def test_real_mark_rejects_a_malformed_line() -> None:
    raw = FakeExecutor()
    parts = FakeParts(gate.wrap(raw))
    mark = _mark(parts, screen)

    result = mark(["draw circle #4", "not an action"])

    assert result is not None and not result.ok
    assert raw.ran == ["draw circle #4"]


def test_real_mark_rejects_an_oversized_batch() -> None:
    raw = FakeExecutor()
    parts = FakeParts(gate.wrap(raw))
    mark = _mark(parts, screen)

    result = mark(["draw circle #4"] * (lines.line_limit() + 1))

    assert result is not None and not result.ok
    assert raw.ran == []


def test_mark_rejects_a_malformed_argument() -> None:
    scene = Scene([tool_call("mark", {"lines": 42})])

    scene.agent().step(0.0)

    assert scene.marked == []
    assert scene.backend.answers == [("c1", "failed")]


def test_act_rejects_a_malformed_argument() -> None:
    scene = Scene([tool_call("act", {"lines": [42]})])

    scene.agent().step(0.0)

    assert scene.executor.actions == []
    assert scene.backend.answers == [("c1", "failed")]


def test_act_rejects_an_oversized_batch() -> None:
    scene = Scene([tool_call("act", {"lines": ["press #1"] * (lines.line_limit() + 1)})])

    scene.agent().step(0.0)

    assert scene.executor.actions == []
    assert scene.backend.answers == [("c1", "failed")]
