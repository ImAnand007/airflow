from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from runtime import axtree, ready, screencache
from runtime import target as command_target
from runtime.actions import Action, parse
from runtime.axtree import Snapshot
from runtime.desktopstate import (
    DesktopState,
    NotificationMetadata,
    RevisionTracker,
)
from runtime.desktopstate.guard import REVISION_KEY, RecordedRevision
from runtime.executor import DONE, Result
from runtime.planner import Call
from runtime.safety import StopFlag
from runtime.session import Report, Session
from tests.support.revisions import WINDOW, Reader, Streams, counting_ax

PID = 41


class Hands:
    dry_run = False

    def __init__(self) -> None:
        self.stop = StopFlag()
        self.ran: list[str] = []

    def run(self, action: Action, snapshot: Snapshot, lang: str, wait: bool = True) -> Result:
        self.ran.append(action.line())
        return Result(DONE, action.line())


class Brain:
    cloud = False

    def __init__(self, replies: list[str], during: Callable[[int], None] | None = None) -> None:
        self.replies = list(replies)
        self.during = during
        self.calls = 0
        self.last = Call(provider="fake", model="fake")

    def plan(self, lang: str, transcript: str, snapshot: Snapshot, history: list[str]) -> Iterator[Action]:
        self.calls += 1
        if self.during is not None:
            self.during(self.calls)
        yield from parse(self.replies.pop(0) if self.replies else "done")


class RecordingSession(Session):
    def _write(self, report: Report) -> None:
        return None


@pytest.fixture(autouse=True)
def clean_state() -> Iterator[None]:
    axtree.forget_context_menu()
    axtree.forget_menus()
    command_target.clear()
    yield
    axtree.forget_context_menu()
    axtree.forget_menus()
    command_target.clear()


def _recording_focus() -> tuple[Streams, screencache.ScreenCache, NotificationMetadata]:
    streams = Streams()
    cache = screencache.ScreenCache(make_observer=streams)
    return streams, cache, NotificationMetadata(window=WINDOW)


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
def test_a_notice_that_left_the_control_as_it_was_costs_no_planner_turn(
    events: list[tuple[str, NotificationMetadata]],
) -> None:
    def emit_during(call: int) -> None:
        if call == 1:
            for name, metadata in events:
                streams.latest().emit(name, metadata)

    streams = Streams()
    cache = screencache.ScreenCache(make_observer=streams)
    hands = Hands()
    brain = Brain(["press #1\ndone"], emit_during)
    session = RecordingSession(brain, hands, Reader(counting_ax()), max_rounds=3, settle_s=0.0,
                               log=lambda *_: None, watch_factory=lambda: cache)

    report = session.handle("press the go button", "en")

    assert report.stale_dropped == 0
    assert hands.ran == ["press #1"]
    assert brain.calls == 1


@pytest.mark.parametrize("change", [{"AXTitle": "Remove"}, {"AXEnabled": False}, {"AXRole": "AXCheckBox"}])
def test_a_control_that_changed_while_the_planner_thinks_drops_the_stale_action(change: dict) -> None:
    streams, cache, metadata = _recording_focus()
    ax = counting_ax()

    def change_during(call: int) -> None:
        if call == 1:
            ax.nodes["go"].update(change)
            streams.latest().emit("AXTitleChanged", metadata)

    hands = Hands()
    brain = Brain(["press #1", "press #2\ndone"], change_during)
    session = RecordingSession(brain, hands, Reader(ax), max_rounds=3, settle_s=0.0,
                               log=lambda *_: None, watch_factory=lambda: cache)

    report = session.handle("press the go button", "en")

    assert report.stale_dropped == 1
    assert hands.ran == ["press #2"]


def test_a_control_with_a_new_number_is_pressed_on_the_number_it_has_now() -> None:
    streams, cache, metadata = _recording_focus()
    ax = counting_ax()
    planned: list[int] = []

    def insert_during(call: int) -> None:
        if call == 1:
            window = next(node for node in ax.nodes.values() if "go" in (node.get("AXChildren") or ()))
            ax.nodes["new"] = {**ax.nodes["go"], "AXTitle": "Arrived"}
            planned.append(len(window["AXChildren"]))
            window["AXChildren"] = ["new", *window["AXChildren"]]
            streams.latest().emit("AXTitleChanged", metadata)

    hands = Hands()
    session = RecordingSession(Brain(["press #1\ndone"], insert_during), hands, Reader(ax), max_rounds=3, settle_s=0.0,
                               log=lambda *_: None, watch_factory=lambda: cache)

    report = session.handle("press the go button", "en")

    assert planned and hands.ran == ["press #2"] and report.stale_dropped == 0


@pytest.mark.parametrize(
    ("name", "metadata"),
    [
        ("AXValueChanged", NotificationMetadata(window="Other")),
        ("AXValueChanged", NotificationMetadata(role="AXProgressIndicator", window=WINDOW)),
    ],
)
def test_an_unrelated_window_or_visual_animation_keeps_the_planned_action(
    name: str,
    metadata: NotificationMetadata,
) -> None:
    streams = Streams()
    cache = screencache.ScreenCache(make_observer=streams)
    hands = Hands()

    def emit_during(call: int) -> None:
        if call == 1:
            streams.latest().emit(name, metadata)

    brain = Brain(["press #1\ndone"], emit_during)
    session = RecordingSession(brain, hands, Reader(counting_ax()), max_rounds=3,
                               settle_s=0.0, log=lambda *_: None, watch_factory=lambda: cache)

    report = session.handle("press the go button", "en")

    assert report.stale_dropped == 0
    assert hands.ran == ["press #1"]


def test_an_event_during_the_read_is_read_again_before_acting() -> None:
    streams = Streams()
    cache = screencache.ScreenCache(make_observer=streams)
    emitted = [False]

    def emit_during_read(element: str) -> None:
        if not emitted[0]:
            emitted[0] = True
            streams.latest().emit("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))

    ax = counting_ax(emit_during_read)
    hands = Hands()
    brain = Brain(["press #1\ndone"])
    session = RecordingSession(brain, hands, Reader(ax), max_rounds=3, settle_s=0.0,
                               log=lambda *_: None, watch_factory=lambda: cache)

    report = session.handle("press the go button", "en")

    assert report.stale_dropped == 0
    assert hands.ran == ["press #1"]
    assert brain.calls == 1


def test_a_structural_event_during_a_direct_read_is_recorded_stale() -> None:
    streams, cache, metadata = _recording_focus()
    emitted = [False]

    def emit_during_read(element: str) -> None:
        if not emitted[0]:
            emitted[0] = True
            streams.latest().emit("AXFocusedUIElementChanged", metadata)

    ax = counting_ax(emit_during_read)
    session = RecordingSession(Brain([]), Hands(), Reader(ax), watch_factory=lambda: cache)

    snapshot = session._read_front(None)

    recorded = snapshot.stats.get(REVISION_KEY)
    assert isinstance(recorded, RecordedRevision)
    assert recorded.is_stale


def test_an_event_during_the_retry_read_is_read_again_before_acting() -> None:
    streams, cache, metadata = _recording_focus()
    armed = [False]
    emitted = [False]

    def emit_during_read(element: str) -> None:
        if armed[0] and not emitted[0]:
            emitted[0] = True
            streams.latest().emit("AXFocusedUIElementChanged", metadata)

    ax = counting_ax(emit_during_read)

    class Busy(RecordingSession):
        def _read_front(self, heard: object) -> Snapshot:
            snapshot = super()._read_front(heard)
            if not armed[0]:
                armed[0] = True
                snapshot.stats = {"window": {"error": "cannot complete"}}
            return snapshot

    hands = Hands()
    brain = Brain(["press #1\ndone"])
    session = Busy(brain, hands, Reader(ax), max_rounds=3, settle_s=0.0,
                   log=lambda *_: None, watch_factory=lambda: cache)

    report = session.handle("press the go button", "en")

    assert report.stale_dropped == 0
    assert hands.ran == ["press #1"]
    assert brain.calls == 1


def test_an_event_during_a_chained_read_keeps_the_chained_action() -> None:
    streams, cache, metadata = _recording_focus()
    emitted = [False]
    hands = Hands()

    def emit_during_read(element: str) -> None:
        if hands.ran and not emitted[0]:
            emitted[0] = True
            streams.latest().emit("AXFocusedUIElementChanged", metadata)

    ax = counting_ax(emit_during_read)
    brain = Brain(["press #1\npress #2\ndone"])
    session = RecordingSession(brain, hands, Reader(ax), max_rounds=3, settle_s=0.0,
                               log=lambda *_: None, watch_factory=lambda: cache)

    report = session.handle("press and press", "en")

    assert report.stale_dropped == 0
    assert hands.ran == ["press #1", "press #2"]
    assert brain.calls == 1


def test_the_production_observer_feeds_the_desktop_state_through_its_listener() -> None:
    state = DesktopState()
    tracker = RevisionTracker(PID, state)
    observer = ready.Observer(PID, describe=lambda element, notification: NotificationMetadata(window=WINDOW))

    assert tracker.attach(observer)
    observer._callback(None, None, "AXFocusedUIElementChanged", None)

    assert state.revisions(PID, WINDOW).focus == 1


def test_a_lost_observer_reconnects_and_the_action_runs_on_a_fresh_read() -> None:
    streams = Streams()
    cache = screencache.ScreenCache(make_observer=streams)

    def lose_during(call: int) -> None:
        if call == 1:
            cache.watch(PID).stop()

    hands = Hands()
    brain = Brain(["press #1\ndone"], lose_during)
    session = RecordingSession(brain, hands, Reader(counting_ax()), max_rounds=3,
                               settle_s=0.0, log=lambda *_: None, watch_factory=lambda: cache)

    report = session.handle("press the go button", "en")

    assert report.stale_dropped == 0
    assert hands.ran == ["press #1"]
    assert len(streams.made) == 2
