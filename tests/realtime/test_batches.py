from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from runtime.fast import config
from runtime.realtime.agent import LiveAgent
from runtime.realtime.enums import EventKind
from runtime.realtime.schema import RealtimeEvent
from runtime.result import FAILED
from tests.realtime.scene import Scene


def tool_call(tool: str, arguments: dict, call_id: str = "c1") -> RealtimeEvent:
    return RealtimeEvent(kind=EventKind.TOOL_CALL, call_id=call_id, tool=tool, arguments=arguments)


def test_act_runs_valid_lines_in_order() -> None:
    scene = Scene([tool_call("act", {"lines": ["press #1", "press #2"]})])

    scene.agent().step(0.0)

    assert [action.line() for action in scene.executor.actions] == ["press #1", "press #2"]
    assert scene.backend.answers == [("c1", "done")]


def test_act_stops_at_the_first_failed_action() -> None:
    scene = Scene([tool_call("act", {"lines": ["press #1", "press #2"]})], status=FAILED)

    scene.agent().step(0.0)

    assert [action.line() for action in scene.executor.actions] == ["press #1"]
    assert scene.backend.answers == [("c1", "failed: failed")]


def test_act_stops_at_an_invalid_line_after_the_valid_prefix() -> None:
    scene = Scene([tool_call("act", {"lines": ["press #1", "not an action", "press #2"]})])

    scene.agent().step(0.0)

    assert [action.line() for action in scene.executor.actions] == ["press #1"]
    assert scene.backend.answers == [("c1", "failed")]


def test_act_stops_at_an_unresolved_description_after_the_valid_prefix() -> None:
    scene = Scene([tool_call("act", {"lines": ["press #1", 'press @"missing"', "press #2"]})])

    scene.agent().step(0.0)

    assert [action.line() for action in scene.executor.actions] == ["press #1"]
    assert scene.backend.answers == [("c1", "failed")]


def test_act_cannot_reuse_a_reference_after_the_screen_revision_changes() -> None:
    scene = Scene([tool_call("find", {"target": "search field"}, "c1"),
                   tool_call("act", {"lines": ["press @t1", "press @t1", "press #2"]}, "c2")])

    scene.agent().step(0.0)

    assert [action.line() for action in scene.executor.actions] == ["press #1"]
    assert scene.backend.answers == [("c1", "t1"), ("c2", "failed")]


def test_act_stops_after_a_guide_transition_in_the_batch() -> None:
    scene = Scene([tool_call("act", {"lines": ["press #1", "press #2"]})])
    scene.executor.on_run = lambda: setattr(scene, "guided", True)

    scene.agent().step(0.0)

    assert [action.line() for action in scene.executor.actions] == ["press #1"]
    assert scene.backend.answers == [("c1", "failed")]


def test_act_refuses_a_mutating_line_while_guided() -> None:
    scene = Scene([tool_call("act", {"lines": ["press #1"]})])
    scene.guided = True

    scene.agent().step(0.0)

    assert scene.executor.actions == []
    assert scene.backend.answers[0][0] == "c1"
    assert scene.backend.answers[0][1].startswith("failed: ")


def test_act_still_allows_a_showing_line_while_guided() -> None:
    scene = Scene([tool_call("act", {"lines": ["draw circle #4"]})])
    scene.guided = True

    scene.agent().step(0.0)

    assert [action.line() for action in scene.executor.actions] == ["draw circle #4"]
    assert scene.backend.answers == [("c1", "done")]


def test_act_stop_wins_over_a_failed_result_and_stays_sticky() -> None:
    scene = Scene([tool_call("act", {"lines": ["press #1", "press #2"]}, "c1")], status=FAILED)
    scene.executor.on_run = scene.stop.set
    agent = scene.agent()

    agent.step(0.0)

    assert [action.line() for action in scene.executor.actions] == ["press #1"]
    assert scene.backend.answers == [("c1", "interrupted")]
    assert scene.stop.is_set()

    scene.backend.queue([tool_call("act", {"lines": ["press #3"]}, "c2")])
    agent.step(0.0)

    assert [action.line() for action in scene.executor.actions] == ["press #1"]
    assert scene.backend.answers[-1] == ("c2", "interrupted")
    assert scene.stop.is_set()


def test_mark_stops_at_an_invalid_line() -> None:
    scene = Scene([tool_call("mark", {"lines": ["draw circle #4", "not an action", 'note "later"']})])

    scene.agent().step(0.0)

    assert scene.marked == [["draw circle #4"]]
    assert scene.backend.answers == [("c1", "failed")]


def test_mark_uses_the_shared_chain_lines_cap() -> None:
    limit = int(config()["chain_lines"])
    scene = Scene([tool_call("mark", {"lines": ["draw circle #4"] * (limit + 2)})])

    scene.agent().step(0.0)

    assert len([line for call in scene.marked for line in call]) == limit
    assert scene.backend.answers == [("c1", "done")]


def test_mark_invalidates_a_previous_reference() -> None:
    scene = Scene([tool_call("find", {"target": "search field"}, "c1"),
                   tool_call("mark", {"lines": ["draw circle #4"]}, "c2"),
                   tool_call("act", {"lines": ["press @t1"]}, "c3")])

    scene.agent().step(0.0)

    assert scene.marked == [["draw circle #4"]]
    assert scene.executor.actions == []
    assert scene.backend.answers == [("c1", "t1"), ("c2", "done"), ("c3", "failed")]


def test_mark_stops_when_a_stop_is_set_during_the_batch() -> None:
    scene = Scene([tool_call("mark", {"lines": ["draw circle #4", 'note "later"']})])

    def mark(raw_lines: Sequence[str]) -> None:
        scene.marked.append(list(raw_lines))
        scene.stop.set()

    agent = LiveAgent(scene.backend, replace(scene.deps(), mark=mark))

    agent.step(0.0)

    assert scene.marked == [["draw circle #4"]]
    assert scene.backend.answers == [("c1", "interrupted")]
    assert scene.stop.is_set()


def test_mark_stops_after_a_guide_transition_in_the_batch() -> None:
    scene = Scene([tool_call("mark", {"lines": ["draw circle #4", 'note "later"']})])

    def mark(raw_lines: Sequence[str]) -> None:
        scene.marked.append(list(raw_lines))
        scene.guided = True

    agent = LiveAgent(scene.backend, replace(scene.deps(), mark=mark))

    agent.step(0.0)

    assert scene.marked == [["draw circle #4"]]
    assert scene.backend.answers == [("c1", "failed")]


def test_mark_refuses_a_mutating_line_while_guided() -> None:
    scene = Scene([tool_call("mark", {"lines": ["press #1", 'note "later"']})])
    scene.guided = True

    scene.agent().step(0.0)

    assert scene.marked == []
    assert scene.backend.answers[0][0] == "c1"
    assert scene.backend.answers[0][1].startswith("failed: ")


def test_mark_allows_drawing_while_guided() -> None:
    scene = Scene([tool_call("mark", {"lines": ["draw circle #4"]})])
    scene.guided = True

    scene.agent().step(0.0)

    assert scene.marked == [["draw circle #4"]]
    assert scene.backend.answers == [("c1", "done")]
