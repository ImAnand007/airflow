from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.binding import Binding
from runtime.fast import config
from runtime.realtime.agent import LiveAgent
from runtime.realtime.build import _run
from runtime.realtime.perception import LiveObservation
from tests.realtime.scene import Scene
from tests.realtime.test_agent_observation import tool_call
from tests.realtime.test_build_guide import FakeParts
from tests.realtime.test_perception import BLACK, INSIDE, OUTSIDE, FakeScreen, context, element, snapshot
from tests.support.live_fakes import FakeExecutor


@pytest.mark.parametrize("change", ["target", "handle", "outside", "sheet"])
def test_a_live_reference_is_verified_at_dispatch(change: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})
    executor = FakeExecutor()
    parts = FakeParts(executor)
    scene = Scene([tool_call("find", {"target": "Go"}, "find")])
    screen = FakeScreen()
    observation = LiveObservation(screen, parts.stop_flag.is_set)
    fresh = snapshot()
    deps = replace(scene.deps(), read_screen=snapshot, observation=observation,
                   run=_run(parts, lambda: fresh, observation))
    agent = LiveAgent(scene.backend, deps)

    try:
        agent.step(0.0)
        assert scene.backend.answers == [("find", "t1")]
        if change == "handle":
            fresh = snapshot([element(handle="replacement")])
        elif change == "sheet":
            fresh.dialog = "sheet"
        else:
            screen.paint(INSIDE if change == "target" else OUTSIDE, BLACK)

        scene.backend.queue([tool_call("act", {"lines": ["press @t1", "key cmd+l"]}, "act")])
        agent.step(0.0)
        assert executor.ran == (["press #1", "key cmd+l"] if change == "outside" else [])
    finally:
        agent.close_observation()


def test_closing_after_an_action_clears_a_new_idle_watch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})
    scene = Scene([tool_call("act", {"lines": ["key cmd+l"]})])
    screen = FakeScreen()
    observation = LiveObservation(screen, scene.stop.is_set)

    def capture() -> None:
        """Start an idle watch even when the upload gate skips a duplicate."""
        window = context()
        observation.on_capture(window, screen.capture(window))

    agent = LiveAgent(scene.backend, replace(scene.deps(), observation=observation, take_picture=capture))
    agent.step(0.0)
    agent.close_observation()

    assert not observation.is_current(Action("press", target=1), snapshot())


def test_window_commands_reject_a_changed_document() -> None:
    screen = FakeScreen()
    screen.enabled = False
    observation = LiveObservation(screen, lambda: False)
    observation.bind(snapshot())

    assert not observation.is_current(Action("back"), snapshot(binding=Binding("other")))
