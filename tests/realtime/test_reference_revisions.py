from __future__ import annotations

from collections.abc import Iterator

import pytest
from PIL import Image

import tests.support.axfakes as F
from runtime import axtree, screencache
from runtime import target as command_target
from runtime.actions import Action
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.desktopstate import NotificationMetadata
from runtime.desktopstate.guard import record_revision
from runtime.picturescreen import Captured
from runtime.realtime.perception import LiveObservation
from tests.support.live_revisions import live_setup, tool_call
from tests.support.perception import FakePixels, FakeScreen
from tests.support.revisions import PID, WINDOW, Streams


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
    ],
)
def test_a_reference_is_refused_even_when_the_final_snapshot_matches(
    events: list[tuple[str, NotificationMetadata]],
) -> None:
    setup = live_setup()

    try:
        setup.agent.step(0.0)
        assert setup.scene.backend.answers == [("find", "t1")]
        for name, metadata in events:
            setup.streams.latest().emit(name, metadata)

        setup.scene.backend.queue([tool_call("act", {"lines": ["press @t1"]}, "act")])
        setup.agent.step(0.0)

        assert setup.executor.ran == []
        assert setup.scene.backend.answers[-1][1].startswith("failed")
        assert setup.cache.revisions(PID, WINDOW).structural() != (0, 0, 0, 0, 0)
    finally:
        setup.agent.close_observation()


def test_a_replacement_window_with_the_same_title_refuses_the_old_reference() -> None:
    setup = live_setup()

    try:
        setup.agent.step(0.0)
        assert setup.scene.backend.answers == [("find", "t1")]
        window = setup.ax.nodes["window"]
        setup.ax.nodes["window two"] = {"AXRole": "AXWindow", "AXTitle": WINDOW,
                                         "AXFrame": list(window["AXFrame"]),
                                         "AXChildren": list(window["AXChildren"])}
        setup.ax.nodes["app"]["AXFocusedWindow"] = "window two"
        for name in ("AXWindowDestroyed", "AXWindowCreated"):
            setup.streams.latest().emit(name, NotificationMetadata(role="AXWindow", window=WINDOW))

        setup.scene.backend.queue([tool_call("act", {"lines": ["press @t1"]}, "act")])
        setup.agent.step(0.0)

        assert setup.executor.ran == []
        assert setup.scene.backend.answers[-1][1].startswith("failed")
    finally:
        setup.agent.close_observation()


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
    setup = live_setup()

    try:
        setup.agent.step(0.0)
        setup.streams.latest().emit(name, metadata)
        setup.scene.backend.queue([tool_call("act", {"lines": ["press @t1"]}, "act")])
        setup.agent.step(0.0)

        assert setup.executor.ran == ["press #1"]
    finally:
        setup.agent.close_observation()


def test_a_fresh_find_rearms_the_revision_guard_after_a_refused_action() -> None:
    setup = live_setup()

    try:
        setup.agent.step(0.0)
        setup.streams.latest().emit("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))
        setup.scene.backend.queue([tool_call("act", {"lines": ["press @t1"]}, "first")])
        setup.agent.step(0.0)
        assert setup.executor.ran == []

        setup.scene.backend.queue([tool_call("find", {"target": "Go"}, "again"),
                                   tool_call("act", {"lines": ["press @t2"]}, "second")])
        setup.agent.step(0.0)

        assert setup.scene.backend.answers[-2:] == [("again", "t2"), ("second", "done")]
        assert setup.scene.backend.answers[1][1].startswith("failed")
        assert setup.executor.ran == ["press #1"]
    finally:
        setup.agent.close_observation()


def test_a_fresh_read_after_a_transient_event_expires_old_references() -> None:
    setup = live_setup()

    try:
        setup.agent.step(0.0)
        setup.streams.latest().emit("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))
        setup.scene.backend.queue([tool_call("find", {"target": "Go"}, "again"),
                                   tool_call("act", {"lines": ["press @t1"]}, "old")])
        setup.agent.step(0.0)

        assert setup.scene.backend.answers[1] == ("again", "t2")
        assert setup.scene.backend.answers[2][1].startswith("failed")
        assert setup.executor.ran == []
    finally:
        setup.agent.close_observation()


def test_a_transient_event_during_a_fresh_find_read_refuses_the_new_reference() -> None:
    setup = live_setup()
    emitted = [False]

    try:
        setup.agent.step(0.0)
        assert setup.scene.backend.answers == [("find", "t1")]

        def emit_during_read(element: str) -> None:
            if not emitted[0]:
                emitted[0] = True
                setup.streams.latest().emit("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))

        setup.ax.during = emit_during_read
        setup.scene.backend.queue([tool_call("find", {"target": "Go"}, "again"),
                                   tool_call("act", {"lines": ["press @t2"]}, "act")])
        setup.agent.step(0.0)

        assert setup.scene.backend.answers[-2] == ("again", "t2")
        assert setup.scene.backend.answers[-1][1].startswith("failed")
        assert setup.executor.ran == []
    finally:
        setup.agent.close_observation()


def test_a_transient_event_during_a_fresh_check_read_expires_old_references() -> None:
    setup = live_setup()
    emitted = [False]

    try:
        setup.agent.step(0.0)
        assert setup.scene.backend.answers == [("find", "t1")]

        def emit_during_read(element: str) -> None:
            if not emitted[0]:
                emitted[0] = True
                setup.streams.latest().emit("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))

        setup.ax.during = emit_during_read
        setup.scene.backend.queue([tool_call("check", {"question": "ready?"}, "check"),
                                   tool_call("act", {"lines": ["press @t1"]}, "old")])
        setup.agent.step(0.0)

        assert setup.scene.backend.answers[-2] == ("check", "yes")
        assert setup.scene.backend.answers[-1][1].startswith("failed")
        assert setup.executor.ran == []
    finally:
        setup.agent.close_observation()


def test_an_event_before_a_fresh_read_expires_old_references() -> None:
    setup = live_setup()
    emitted = [False]

    def emit_on_front() -> None:
        if not emitted[0]:
            emitted[0] = True
            setup.streams.latest().emit("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))

    try:
        setup.agent.step(0.0)
        assert setup.scene.backend.answers == [("find", "t1")]
        setup.reader.on_front = emit_on_front
        setup.scene.backend.queue([tool_call("find", {"target": "Go"}, "again"),
                                   tool_call("act", {"lines": ["press @t1"]}, "old")])
        setup.agent.step(0.0)

        assert setup.scene.backend.answers[-2] == ("again", "t2")
        assert setup.scene.backend.answers[-1][1].startswith("failed")
        assert setup.executor.ran == []
    finally:
        setup.agent.close_observation()


class RacingScreen(FakeScreen):
    def __init__(self, captured: Captured) -> None:
        super().__init__(captured_result=captured)
        self.on_capture = None

    def capture(self, context: object) -> Captured | None:
        captured = super().capture(context)
        if self.on_capture is not None:
            on_capture, self.on_capture = self.on_capture, None
            on_capture()
        return captured


def test_a_structural_event_during_the_visual_check_refuses_the_action() -> None:
    streams = Streams()
    cache = screencache.ScreenCache(make_observer=streams)
    snapshot = Snapshot(app={"name": "Notes", "bundle_id": "com.apple.Notes", "pid": PID},
                        window=WINDOW, binding=Binding("window"),
                        elements=[Element(1, "AXButton", "button", "Go", frame=[10.0, 10.0, 20.0, 20.0])])
    record_revision(snapshot, cache.watch(PID))
    image = Image.new("RGB", (60, 60), (255, 255, 255))
    screen = RacingScreen(Captured(image, [0.0, 0.0, 60.0, 60.0], FakePixels(fitted=image), 7))
    observation = LiveObservation(screen, lambda: False, cache)
    observation.bind(snapshot)
    try:
        screen.on_capture = lambda: streams.latest().emit(
            "AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))
        assert not observation.is_current(Action("press", target=1), snapshot)
    finally:
        observation.clear()


def test_lost_observer_refuses_an_old_reference_and_reconnect_rearms_it() -> None:
    setup = live_setup()

    try:
        setup.agent.step(0.0)
        setup.cache.watch(PID).stop()
        setup.scene.backend.queue([tool_call("act", {"lines": ["press @t1"]}, "lost")])
        setup.agent.step(0.0)
        assert setup.executor.ran == []
        assert setup.scene.backend.answers[-1][1].startswith("failed")
        assert len(setup.streams.made) == 2

        setup.scene.backend.queue([tool_call("find", {"target": "Go"}, "again"),
                                   tool_call("act", {"lines": ["press @t2"]}, "second")])
        setup.agent.step(0.0)

        assert setup.executor.ran == ["press #1"]
        assert setup.scene.backend.answers[-2:] == [("again", "t2"), ("second", "done")]
    finally:
        setup.agent.close_observation()
