from __future__ import annotations

from collections.abc import Callable

from runtime import screencache
from runtime.actions import Action
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.desktopstate import NotificationMetadata
from runtime.desktopstate.guard import record_revision
from runtime.frames.schema import Thumbnail
from runtime.perception.schema import Region, View
from runtime.perception.turn import VisualTurn
from tests.support.revisions import Streams

APP = {"name": "Board", "bundle_id": "org.example.board", "pid": 7}
WINDOW = "Board"
BINDING = Binding("window", (0,), "page", "https://board.example.org/")
FRAME = (0.0, 0.0, 40.0, 20.0)
TARGET = [10.0, 5.0, 10.0, 10.0]
PRESS = Action("press", target=1)


def base_snapshot() -> Snapshot:
    return Snapshot(app={**APP}, window=WINDOW, binding=BINDING,
                    elements=[Element(1, "AXButton", "button", "Go", frame=list(TARGET))])


def view() -> View:
    thumbnail = Thumbnail(bytes([10]) * 800, (40, 20), 1.0, "signature", 0.0)
    return View(7, FRAME, thumbnail)


class Watch:
    def __init__(self) -> None:
        self.on_check: Callable[[], None] | None = None
        self.lost = False

    def is_current(self, regions: tuple[Region, ...]) -> bool:
        if self.on_check is not None:
            on_check, self.on_check = self.on_check, None
            on_check()
        return not self.lost

    def is_lost(self) -> bool:
        return self.lost

    def take_moved(self) -> bool:
        return True

    def close(self) -> None:
        return None


class Factory:
    def __init__(self) -> None:
        self.watches: list[Watch] = []

    def __call__(self, screen: object, context: object, initial: object) -> Watch:
        watch = Watch()
        self.watches.append(watch)
        return watch


class Screen:
    captures = 0


def guarded_turn() -> tuple[VisualTurn, Snapshot, Streams, Factory]:
    streams = Streams()
    cache = screencache.ScreenCache(make_observer=streams)
    snapshot = base_snapshot()
    record_revision(snapshot, cache.watch(APP["pid"]))
    factory = Factory()
    turn = VisualTurn(lambda: False, factory, cache)
    turn.arm(snapshot, cache)
    return turn, snapshot, streams, factory


def test_an_unarmed_structural_turn_allows_a_native_control_without_a_frame() -> None:
    turn, snapshot, _, _ = guarded_turn()
    snapshot.elements[0].frame = None
    snapshot.elements[0].handle = "ax-go"

    assert turn.is_current(PRESS, snapshot, None)


def test_a_structural_event_during_the_visual_check_rejects_the_action() -> None:
    turn, snapshot, streams, factory = guarded_turn()
    turn.begin(Screen(), snapshot, view())
    factory.watches[-1].on_check = lambda: streams.latest().emit(
        "AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))

    assert not turn.is_current(PRESS, snapshot, None)


def test_a_structural_event_after_arming_rejects_an_unarmed_action() -> None:
    turn, snapshot, streams, _ = guarded_turn()
    streams.latest().emit("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))

    assert not turn.is_current(Action("press", target=1), snapshot, None)


def test_an_unrecorded_snapshot_cannot_arm_a_listening_guard() -> None:
    streams = Streams()
    cache = screencache.ScreenCache(make_observer=streams)
    snapshot = base_snapshot()
    cache.watch(APP["pid"])
    turn = VisualTurn(lambda: False, Factory(), cache)
    turn.arm(snapshot, cache)

    assert not turn.is_current(PRESS, snapshot, None)
