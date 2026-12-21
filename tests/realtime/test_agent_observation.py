from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.realtime.agent import LiveAgent
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeBackend
from runtime.realtime.resolver import Found
from runtime.realtime.runner import ConversationRunner, SessionTap
from runtime.realtime.schema import RealtimeEvent
from runtime.result import Result
from runtime.snapshot import Snapshot
from tests.realtime.scene import FakeTaskRunner, Scene, screen
from tests.realtime.test_runner_conversation import FakeMicrophone, MovingClock


class FakeObservation:
    def __init__(self) -> None:
        self.bound: list[Snapshot] = []
        self.events: list[str] = []
        self.clears = 0
        self.changes = 0
        self.changed = False
        self.clear_error: Exception | None = None

    def bind(self, snapshot: Snapshot) -> None:
        self.bound.append(snapshot)
        self.events.append("bind")

    def clear(self) -> None:
        self.clears += 1
        self.events.append("clear")
        if self.clear_error is not None:
            raise self.clear_error

    def has_changed(self) -> bool:
        self.changes += 1
        self.events.append("changed")
        return self.changed


class ChangedTask(FakeTaskRunner):
    def __init__(self) -> None:
        super().__init__()
        self.changed = False

    def consume_screen_change(self) -> bool:
        changed, self.changed = self.changed, False
        return changed


def tool_call(tool: str, arguments: dict, call_id: str = "c1") -> RealtimeEvent:
    return RealtimeEvent(kind=EventKind.TOOL_CALL, call_id=call_id, tool=tool, arguments=arguments)


def observed_agent(scene: Scene, observation: FakeObservation, **changes: object) -> LiveAgent:
    deps = replace(scene.deps(), observation=observation, **changes)
    return LiveAgent(scene.backend, deps)


def test_a_new_screen_snapshot_is_bound_to_the_observation() -> None:
    scene = Scene([tool_call("check", {"question": "ready?"})])
    observation = FakeObservation()
    observation.changed = True

    observed_agent(scene, observation).step(0.0)

    assert len(observation.bound) == 1
    assert observation.bound[0].app["name"] == "Fake"
    assert observation.clears == 0


def test_find_and_check_each_force_a_fresh_screen_read() -> None:
    scene = Scene([tool_call("find", {"target": "search field"}, "find"),
                   tool_call("check", {"question": "ready?"}, "check")])
    observation = FakeObservation()

    observed_agent(scene, observation).step(0.0)

    assert scene.reads == 2
    assert len(observation.bound) == 2
    assert observation.bound[0] is not observation.bound[1]


def test_find_preserves_references_when_the_screen_has_not_changed() -> None:
    scene = Scene([tool_call("find", {"target": "search field"}, "a"),
                   tool_call("find", {"target": "Result one"}, "b")])
    observation = FakeObservation()
    agent = observed_agent(scene, observation)
    agent.step(0.0)

    assert observation.clears == 0

    scene.backend.queue([tool_call("act", {"lines": ["press @t1"]}, "c")])
    agent.step(0.0)

    assert scene.backend.answers == [("a", "t1"), ("b", "t2"), ("c", "done")]
    assert scene.reads == 2
    assert observation.clears == 1
    assert [action.line() for action in scene.executor.actions] == ["press #1"]


def test_act_uses_the_bound_snapshot_without_checking_external_change() -> None:
    scene = Scene([tool_call("find", {"target": "search field"}, "find")])
    observation = FakeObservation()
    agent = observed_agent(scene, observation)
    agent.step(0.0)
    checks, clears = observation.changes, observation.clears
    observation.changed = True
    scene.backend.queue([tool_call("act", {"lines": ["press @t1"]}, "act")])

    agent.step(0.0)

    assert scene.backend.answers[-1] == ("act", "done")
    assert [action.line() for action in scene.executor.actions] == ["press #1"]
    assert observation.changes == checks
    assert observation.clears == clears + 1
    assert scene.reads == 1


def test_act_description_uses_the_cached_screen_without_a_fresh_read() -> None:
    scene = Scene([tool_call("check", {"question": "ready?"}, "check"),
                   tool_call("act", {"lines": ['press @"search field"']}, "act")])
    observation = FakeObservation()

    observed_agent(scene, observation).step(0.0)

    assert scene.reads == 1
    assert [action.line() for action in scene.executor.actions] == ["press #1"]


@pytest.mark.parametrize("event, answer", [
    (tool_call("find", {"target": "Result one"}, "b"), "t2"),
    (tool_call("check", {"question": "ready?"}, "b"), "yes"),
])
def test_external_change_before_find_or_check_expires_references(event: RealtimeEvent,
                                                                 answer: str) -> None:
    scene = Scene([tool_call("find", {"target": "search field"}, "a")])
    observation = FakeObservation()
    agent = observed_agent(scene, observation)
    agent.step(0.0)
    observation.changed = True
    scene.backend.queue([event, tool_call("act", {"lines": ["press @t1"]}, "c")])

    agent.step(0.0)

    assert scene.backend.answers == [("a", "t1"), ("b", answer), ("c", "failed")]
    assert observation.events == ["changed", "bind", "changed", "clear", "bind"]
    assert scene.executor.actions == []


def test_a_failed_action_still_clears_observation_and_references() -> None:
    scene = Scene([tool_call("find", {"target": "search field"}, "find"),
                   tool_call("act", {"lines": ["press #1"]}, "act")])
    observation = FakeObservation()

    def fail(action: Action) -> Result:
        raise ValueError("executor failed")

    agent = observed_agent(scene, observation, run=fail)
    agent.step(0.0)
    scene.backend.queue([tool_call("act", {"lines": ["press @t1"]}, "later")])

    agent.step(0.0)

    assert scene.backend.answers[-3:] == [("find", "t1"), ("act", "failed: executor failed"),
                                          ("later", "failed")]
    assert observation.clears == 1
    assert scene.executor.actions == []


@pytest.mark.parametrize("trigger", ["barge_in", "task"])
def test_barge_in_and_task_completion_clear_observation_and_references(trigger: str) -> None:
    scene = Scene([tool_call("find", {"target": "search field"}, "a")])
    observation = FakeObservation()
    task = ChangedTask()
    agent = observed_agent(scene, observation, task=task)
    agent.step(0.0)
    if trigger == "barge_in":
        agent.interrupt()
        scene.stop.clear()
    else:
        task.changed = True
        agent.step(0.0)
    scene.backend.queue([tool_call("act", {"lines": ["press @t1"]}, "b")])
    agent.step(0.0)

    assert observation.clears == 1
    assert scene.backend.answers[-1] == ("b", "failed")
    assert scene.executor.actions == []


def test_terminal_event_clears_observation_and_references() -> None:
    scene = Scene([tool_call("find", {"target": "search field"}, "a")])
    observation = FakeObservation()
    agent = observed_agent(scene, observation)
    agent.step(0.0)
    scene.backend.queue([RealtimeEvent(kind=EventKind.FAILED, text="gone")])

    agent.step(0.0)
    agent.close_observation()

    assert agent.is_closed
    assert observation.clears == 1
    assert agent._references == {}


def test_close_observation_is_idempotent_and_unbinds_future_snapshots() -> None:
    scene = Scene([tool_call("find", {"target": "search field"}, "a")])
    observation = FakeObservation()
    agent = observed_agent(scene, observation)
    agent.step(0.0)

    agent.close_observation()
    agent.close_observation()
    scene.backend.queue([tool_call("check", {"question": "ready?"}, "b")])
    agent.step(0.0)

    assert observation.clears == 1
    assert len(observation.bound) == 1
    assert agent._references == {}


@pytest.mark.parametrize("clear_error", [None, RuntimeError("observer failed")])
def test_runner_cleanup_clears_observation_and_finishes_session(clear_error: Exception | None) -> None:
    scene = Scene()
    observation = FakeObservation()
    observation.clear_error = clear_error
    backend = FakeBackend()
    tap = SessionTap(backend, lambda kind, data: None, "en")
    agent = observed_agent(scene, observation)
    runner = ConversationRunner(tap, agent, FakeMicrophone(failure=RuntimeError("microphone broke")),
                                MovingClock(), scene.stop, scene.task)

    with pytest.raises(RuntimeError):
        runner._drive()

    assert observation.clears == 1
    assert scene.task.cancelled
    assert backend.closed


def test_act_rejects_a_reference_resolved_while_the_task_changes() -> None:
    scene = Scene([tool_call("act", {"lines": ['press @"search field"']})])
    observation = FakeObservation()
    task = ChangedTask()

    class ChangingResolver:
        def find(self, description: str, snapshot: Snapshot) -> Found | None:
            task.changed = True
            return Found(element_id=1)

    deps = replace(scene.deps(), observation=observation, task=task)
    agent = LiveAgent(scene.backend, deps, resolver=ChangingResolver())
    agent.step(0.0)

    assert scene.executor.actions == []
    assert scene.backend.answers == [("c1", "failed")]
    assert observation.clears == 1


def test_tools_without_a_screen_do_not_read_the_screen() -> None:
    scene = Scene([tool_call("say", {"text": "hello"}, "say"),
                   tool_call("mark", {"lines": ["draw circle #4"]}, "mark"),
                   tool_call("task", {"operation": "status"}, "task")])
    observation = FakeObservation()

    observed_agent(scene, observation).step(0.0)

    assert scene.reads == 0
    assert observation.bound == []


def test_changed_snapshot_expires_references_even_when_observation_is_unchanged() -> None:
    scene = Scene([tool_call("find", {"target": "search field"}, "a")])
    current = [screen()]
    scene.read_screen = lambda: current[0]
    agent = observed_agent(scene, FakeObservation())
    agent.step(0.0)
    current[0] = screen()
    current[0].elements[0] = replace(current[0].elements[0], label="Delete", handle="other")
    scene.backend.queue([tool_call("find", {"target": "Result one"}, "b"),
                         tool_call("act", {"lines": ["press @t1"]}, "c")])

    agent.step(0.0)

    assert scene.backend.answers == [("a", "t1"), ("b", "t2"), ("c", "failed")]
    assert scene.executor.actions == []


def test_a_stop_skips_picture_capture_and_send() -> None:
    scene = Scene()
    scene.stop.set()
    observed_agent(scene, FakeObservation()).step(0.0)

    assert scene.captures == 0
    assert scene.backend.pictures == []
