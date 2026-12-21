from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from types import SimpleNamespace

import pytest

import tests.support.axfakes as F
from runtime import axtree, screencache
from runtime import target as command_target
from runtime.desktopstate import NotificationMetadata, ObservedNotification
from runtime.realtime.agent import LiveAgent
from runtime.realtime.build import _run, _screen_reader
from runtime.realtime.perception import LiveObservation
from tests.realtime.scene import Scene
from tests.realtime.test_agent_observation import tool_call
from tests.realtime.test_build_guide import FakeParts
from tests.realtime.test_perception import FakeScreen
from tests.support.live_fakes import FakeExecutor

WINDOW = "Notes"
PID = F.APP["pid"]


def page_nodes() -> dict[str, dict]:
    nodes: dict[str, dict] = {
        "app": {"AXFocusedWindow": "window", "AXMenuBar": "menubar"},
        "window": {"AXRole": "AXWindow", "AXTitle": WINDOW, "AXFrame": [0, 0, 600, 400],
                   "AXChildren": ["go", "cancel", "help", "one", "two", "three"]},
        "menubar": {"AXRole": "AXMenuBar", "AXChildren": []},
    }
    for name, title in (("go", "Go"), ("cancel", "Cancel"), ("help", "Help"),
                        ("one", "One"), ("two", "Two"), ("three", "Three")):
        nodes[name] = {"AXRole": "AXButton", "AXTitle": title, "AXFrame": [20, 20, 80, 30]}
    return nodes


class Stream:
    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.heard = 1
        self.last_at = 0.0
        self.listeners: list[Callable[[ObservedNotification], None]] = []

    def start(self) -> bool:
        return True

    def stop(self) -> None:
        self.listeners.clear()

    def on_notification(self, listener: Callable[[ObservedNotification], None]) -> None:
        self.listeners.append(listener)

    def emit(self, name: str, metadata: NotificationMetadata | None = None) -> None:
        self.heard += 1
        self.last_at += 0.001
        observed = ObservedNotification(self.pid, name, self.last_at, metadata or NotificationMetadata())
        for listener in tuple(self.listeners):
            listener(observed)


class Streams:
    def __init__(self) -> None:
        self.made: list[Stream] = []

    def __call__(self, pid: int) -> Stream:
        stream = Stream(pid)
        self.made.append(stream)
        return stream

    def latest(self) -> Stream:
        return self.made[-1]


class Reader(F.FakeReader):
    def __init__(self, ax: F.CountingAX) -> None:
        super().__init__(ax)
        self.pumps: list[float] = []

    def pump(self, seconds: float) -> None:
        self.pumps.append(seconds)


def counting_ax() -> F.CountingAX:
    ax = F.CountingAX(page_nodes())
    ax.last_error = None
    return ax


def live_setup() -> tuple[LiveAgent, Scene, FakeExecutor, Streams, screencache.ScreenCache, LiveObservation]:
    streams = Streams()
    cache = screencache.ScreenCache(make_observer=streams)
    executor = FakeExecutor()
    parts = FakeParts(executor)
    parts.reader = Reader(counting_ax())
    parts.live.session = SimpleNamespace(watches=cache, brain=object())
    screen = FakeScreen()
    screen.enabled = False
    observation = LiveObservation(screen, parts.stop_flag.is_set, cache)
    scene = Scene([tool_call("find", {"target": "Go"}, "find")])
    read_screen = _screen_reader(parts)
    deps = replace(scene.deps(), read_screen=read_screen, observation=observation,
                   run=_run(parts, read_screen, observation))
    agent = LiveAgent(scene.backend, deps)
    return agent, scene, executor, streams, cache, observation


@pytest.fixture(autouse=True)
def clean_state() -> Iterator[None]:
    axtree.forget_context_menu()
    axtree.forget_menus()
    command_target.clear()
    yield
    axtree.forget_context_menu()
    axtree.forget_menus()
    command_target.clear()


@pytest.mark.parametrize(
    "events",
    [
        [("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW)),
         ("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))],
        [("AXSheetCreated", NotificationMetadata(window=WINDOW)),
         ("AXUIElementDestroyed", NotificationMetadata(role="AXSheet", window=WINDOW))],
        [("AXWindowDestroyed", NotificationMetadata(role="AXWindow", window=WINDOW)),
         ("AXWindowCreated", NotificationMetadata(role="AXWindow", window=WINDOW))],
    ],
)
def test_a_reference_is_refused_even_when_the_final_snapshot_matches(
    events: list[tuple[str, NotificationMetadata]],
) -> None:
    agent, scene, executor, streams, cache, observation = live_setup()

    try:
        agent.step(0.0)
        assert scene.backend.answers == [("find", "t1")]
        for name, metadata in events:
            streams.latest().emit(name, metadata)

        scene.backend.queue([tool_call("act", {"lines": ["press @t1"]}, "act")])
        agent.step(0.0)

        assert executor.ran == []
        assert scene.backend.answers[-1][0] == "act"
        assert scene.backend.answers[-1][1].startswith("failed")
        assert cache.revisions(PID, WINDOW).structural() != (0, 0, 0, 0, 0)
    finally:
        agent.close_observation()


@pytest.mark.parametrize(
    ("name", "metadata"),
    [
        ("AXValueChanged", NotificationMetadata(window="Other")),
        ("AXValueChanged", NotificationMetadata(role="AXProgressIndicator", window=WINDOW)),
    ],
)
def test_an_unrelated_window_or_visual_animation_keeps_the_reference(
    name: str,
    metadata: NotificationMetadata,
) -> None:
    agent, scene, executor, streams, _, _ = live_setup()

    try:
        agent.step(0.0)
        streams.latest().emit(name, metadata)
        scene.backend.queue([tool_call("act", {"lines": ["press @t1"]}, "act")])
        agent.step(0.0)

        assert executor.ran == ["press #1"]
    finally:
        agent.close_observation()


def test_a_fresh_find_rearms_the_revision_guard_after_a_refused_action() -> None:
    agent, scene, executor, streams, _, _ = live_setup()

    try:
        agent.step(0.0)
        streams.latest().emit("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))
        scene.backend.queue([tool_call("act", {"lines": ["press @t1"]}, "first")])
        agent.step(0.0)
        assert executor.ran == []

        scene.backend.queue([tool_call("find", {"target": "Go"}, "again"),
                             tool_call("act", {"lines": ["press @t2"]}, "second")])
        agent.step(0.0)

        assert scene.backend.answers[-2:] == [("again", "t2"), ("second", "done")]
        assert scene.backend.answers[1][1].startswith("failed")
        assert executor.ran == ["press #1"]
    finally:
        agent.close_observation()


def test_a_fresh_read_after_a_transient_event_expires_old_references() -> None:
    agent, scene, executor, streams, _, _ = live_setup()

    try:
        agent.step(0.0)
        streams.latest().emit("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))
        scene.backend.queue([tool_call("find", {"target": "Go"}, "again"),
                             tool_call("act", {"lines": ["press @t1"]}, "old")])
        agent.step(0.0)

        assert scene.backend.answers[1] == ("again", "t2")
        assert scene.backend.answers[2][1].startswith("failed")
        assert executor.ran == []
    finally:
        agent.close_observation()


def test_lost_observer_refuses_an_old_reference_and_reconnect_rearms_it() -> None:
    agent, scene, executor, streams, cache, _ = live_setup()

    try:
        agent.step(0.0)
        cache.watch(PID).stop()
        scene.backend.queue([tool_call("act", {"lines": ["press @t1"]}, "lost")])
        agent.step(0.0)
        assert executor.ran == []
        assert scene.backend.answers[-1][1].startswith("failed")
        assert len(streams.made) == 2

        scene.backend.queue([tool_call("find", {"target": "Go"}, "again"),
                             tool_call("act", {"lines": ["press @t2"]}, "second")])
        agent.step(0.0)

        assert executor.ran == ["press #1"]
        assert scene.backend.answers[-2:] == [("again", "t2"), ("second", "done")]
    finally:
        agent.close_observation()
