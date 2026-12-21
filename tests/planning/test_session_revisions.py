from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

import tests.support.axfakes as F
from runtime import axtree, ready, screencache
from runtime import target as command_target
from runtime.actions import Action, parse
from runtime.axtree import Snapshot
from runtime.desktopstate import (
    DesktopState,
    NotificationMetadata,
    ObservedNotification,
    RevisionTracker,
)
from runtime.executor import DONE, Result
from runtime.planner import Call
from runtime.safety import StopFlag
from runtime.session import Report, Session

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
def test_a_structural_event_while_the_planner_thinks_drops_the_stale_action(
    events: list[tuple[str, NotificationMetadata]],
) -> None:
    def emit_during(call: int) -> None:
        if call == 1:
            for name, metadata in events:
                streams.latest().emit(name, metadata)

    streams = Streams()
    cache = screencache.ScreenCache(make_observer=streams)
    ax = counting_ax()
    hands = Hands()
    brain = Brain(["press #1", "press #1\ndone"], emit_during)
    session = RecordingSession(brain, hands, Reader(ax), max_rounds=3, settle_s=0.0,
                               log=lambda *_: None, watch_factory=lambda: cache)

    report = session.handle("press the go button", "en")

    assert report.stale_dropped == 1
    assert hands.ran == ["press #1"]
    assert brain.calls == 2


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


def test_an_event_during_the_read_makes_the_planner_read_again_before_acting() -> None:
    streams = Streams()
    cache = screencache.ScreenCache(make_observer=streams)
    emitted = [False]

    def emit_during_read(element: str) -> None:
        if not emitted[0]:
            emitted[0] = True
            streams.latest().emit("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))

    ax = F.CountingAX(page_nodes(), during=emit_during_read)
    ax.last_error = None
    hands = Hands()
    brain = Brain(["press #1", "press #1\ndone"])
    session = RecordingSession(brain, hands, Reader(ax), max_rounds=3, settle_s=0.0,
                               log=lambda *_: None, watch_factory=lambda: cache)

    report = session.handle("press the go button", "en")

    assert report.stale_dropped == 1
    assert hands.ran == ["press #1"]
    assert brain.calls == 2


def test_the_production_observer_feeds_the_desktop_state_through_its_listener() -> None:
    state = DesktopState()
    tracker = RevisionTracker(PID, state)
    observer = ready.Observer(PID, describe=lambda element, notification: NotificationMetadata(window=WINDOW))

    assert tracker.attach(observer)
    observer._callback(None, None, "AXFocusedUIElementChanged", None)

    assert state.revisions(PID, WINDOW).focus == 1


def test_lost_observer_drops_the_action_and_reconnect_rearms_a_fresh_read() -> None:
    streams = Streams()
    cache = screencache.ScreenCache(make_observer=streams)

    def lose_during(call: int) -> None:
        if call == 1:
            cache.watch(PID).stop()

    hands = Hands()
    brain = Brain(["press #1", "press #1\ndone"], lose_during)
    session = RecordingSession(brain, hands, Reader(counting_ax()), max_rounds=3,
                               settle_s=0.0, log=lambda *_: None, watch_factory=lambda: cache)

    report = session.handle("press the go button", "en")

    assert report.stale_dropped == 1
    assert hands.ran == ["press #1"]
    assert len(streams.made) == 2
