from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.frames.schema import Thumbnail
from runtime.picturebudget import PictureContext, take_context
from runtime.perception.regions import regions_for
from runtime.perception.schema import Region, View
from runtime.perception.turn import VisualTurn

APP = {"name": "Board", "bundle_id": "org.example.board", "pid": 7}
BINDING = Binding("window", (0,), "page", "https://board.example.org/")
WIDTH, HEIGHT = 40, 20
FRAME = (100.0, 50.0, float(WIDTH), float(HEIGHT))
ORIGIN = [100.0, 50.0, 40.0, 20.0]
TARGET_FRAME = [110.0, 55.0, 10.0, 10.0]
TARGET: Region = (110.0, 55.0, 10.0, 10.0)
UNRELATED: Region = (130.0, 55.0, 5.0, 5.0)
PRESS = Action("press", target=1)
OPEN_APP = Action("open_app", text="Notes")
BAD_ORIGIN = [float("nan"), 50.0, 40.0, 20.0]


def base_snapshot() -> Snapshot:
    return Snapshot(app={**APP}, window="Board", binding=BINDING,
                    elements=[Element(1, "AXButton", "button", "Draw", frame=list(TARGET_FRAME))])


def thumbnail() -> Thumbnail:
    return Thumbnail(bytes([10]) * (WIDTH * HEIGHT), (WIDTH, HEIGHT), 1.0, "signature", 0.0)


def view(number: int = 7, frame: tuple[float, float, float, float] = FRAME,
         thumb: Thumbnail | None = None) -> View:
    return View(number, frame, thumb if thumb is not None else thumbnail())


class FakeScreen:
    captures = 0

    def capture(self, context: PictureContext) -> None:
        self.captures += 1


class FakeWatch:
    def __init__(self) -> None:
        self.closed = 0
        self.lost = False
        self.lose_on_check = False
        self.changed_regions: set[Region] = set()
        self.region_checks: list[tuple[Region, ...]] = []

    def is_current(self, regions: tuple[Region, ...]) -> bool:
        self.region_checks.append(regions)
        if self.lose_on_check:
            self.lost = True
        if self.lost:
            return False
        return all(region not in self.changed_regions for region in regions)

    def has_changed(self) -> bool:
        return bool(self.changed_regions) or self.lost

    def is_lost(self) -> bool:
        return self.lost

    def close(self) -> None:
        self.closed += 1


class WatchFactory:
    def __init__(self) -> None:
        self.calls: list[tuple[FakeScreen, PictureContext, View]] = []
        self.watches: list[FakeWatch] = []

    def __call__(self, screen: FakeScreen, context: PictureContext, initial: View) -> FakeWatch:
        self.calls.append((screen, context, initial))
        watch = FakeWatch()
        self.watches.append(watch)
        return watch


class Scene:
    def __init__(self, arm: bool = True) -> None:
        self.stopped = [False]
        self.factory = WatchFactory()
        self.turn = VisualTurn(lambda: self.stopped[0], self.factory)
        self.screen = FakeScreen()
        self.snap = base_snapshot()
        self.initial = view()
        if arm:
            self.turn.begin(self.screen, self.snap, self.initial)

    @property
    def watch(self) -> FakeWatch:
        return self.factory.watches[-1]


BROKEN_VIEWS: tuple[View | None, ...] = (
    None, view(number=0), view(frame=(100.0, 50.0, 0.0, 20.0)),
    view(frame=(100.0, 50.0, float("nan"), 20.0)), view(frame=(1e308, 50.0, 1e308, 20.0)),
    view(thumb=Thumbnail(b"short", (WIDTH, HEIGHT), 1.0, "signature", 0.0)),
    view(thumb=Thumbnail(bytes(WIDTH * HEIGHT), (0, HEIGHT), 1.0, "signature", 0.0)),
    view(thumb=replace(thumbnail(), scale=0.0)))
UNBINDABLE: tuple[Snapshot, ...] = (
    replace(base_snapshot(), binding=None), replace(base_snapshot(), scope="sheet"),
    replace(base_snapshot(), context_menu=True))
CHANGED_IDENTITY: tuple[Snapshot, ...] = UNBINDABLE + (
    replace(base_snapshot(), app={**APP, "pid": 8}),
    replace(base_snapshot(), app={**APP, "bundle_id": "org.example.other"}),
    replace(base_snapshot(), binding=Binding("other")),
    replace(base_snapshot(), binding=Binding("window", (0,), "page", "https://other.example.org/")),
    replace(base_snapshot(), window="Other", binding=Binding("window")), replace(base_snapshot(), dialog="sheet"))
BAD_GEOMETRY: tuple[tuple[Action, list[float] | None], ...] = (
    (Action("press", target=99), None), (Action("press", target=True), None),
    (Action("drag", target=1, dx=3), None), (Action("open_app", text="Notes", target=1), None),
    (Action("press", target=1, start=(5, 5)), BAD_ORIGIN),
    (Action("press", target=1, start=(5, 5)), [100.0, 50.0, 0.0, 20.0]))
INDEPENDENT_ACTIONS: tuple[Action, ...] = (
    OPEN_APP, Action("open_url", text="https://example.org/"),
    Action("open_path", text="~/Downloads"))


def test_unarmed_turn_allows_actions_without_geometry_or_stop() -> None:
    scene = Scene(arm=False)
    scene.stopped[0] = True

    assert scene.turn.is_current(Action("press", target=99), scene.snap, BAD_ORIGIN)
    assert scene.turn.is_current(PRESS, scene.snap, None)
    assert not scene.factory.calls


def test_begin_binds_context_and_passes_screen_context_and_view_to_factory() -> None:
    scene = Scene()

    assert len(scene.factory.calls) == 1
    screen, context, initial = scene.factory.calls[0]
    assert screen is scene.screen
    assert context == take_context(scene.snap)
    assert initial is scene.initial
    assert scene.screen.captures == 0


@pytest.mark.parametrize("broken", BROKEN_VIEWS)
def test_begin_with_invalid_view_arms_a_closed_guard(broken: View | None) -> None:
    scene = Scene(arm=False)
    scene.turn.begin(scene.screen, scene.snap, broken)

    assert not scene.factory.calls and not scene.turn.is_current(PRESS, scene.snap, None)
    assert scene.turn.is_current(OPEN_APP, scene.snap, None)


@pytest.mark.parametrize("broken", UNBINDABLE)
def test_begin_without_bindable_context_arms_a_closed_guard(broken: Snapshot) -> None:
    scene = Scene(arm=False)
    scene.turn.begin(scene.screen, broken, scene.initial)

    assert not scene.factory.calls
    assert not scene.turn.is_current(PRESS, broken, None)


def test_begin_when_stopped_does_not_start_a_watch() -> None:
    scene = Scene(arm=False)
    scene.stopped[0] = True
    scene.turn.begin(scene.screen, scene.snap, scene.initial)

    assert not scene.factory.calls and not scene.turn.is_current(PRESS, scene.snap, None)
    assert not scene.turn.is_current(OPEN_APP, scene.snap, None)


def test_current_action_checks_the_regions_for_its_origin_and_target() -> None:
    scene = Scene()

    assert scene.turn.is_current(Action("press", target=1, start=(12, 8)), scene.snap, ORIGIN)
    assert scene.watch.region_checks == [((88.0, 34.0, 48.0, 48.0),)]


def test_only_regions_for_the_action_decide_change() -> None:
    scene = Scene()
    scene.watch.changed_regions.add(UNRELATED)

    assert scene.watch.has_changed()
    assert scene.turn.is_current(PRESS, scene.snap, None)
    scene.watch.changed_regions.add(TARGET)
    assert not scene.turn.is_current(PRESS, scene.snap, None)


def test_empty_region_action_only_checks_identity() -> None:
    scene = Scene()
    action = Action("key", text="cmd+l")
    scene.watch.changed_regions.add(TARGET)

    assert regions_for(action, scene.snap) == ()
    assert scene.turn.is_current(action, scene.snap, None)
    assert scene.watch.region_checks == [()]
    scene.watch.lost = True
    assert not scene.turn.is_current(action, scene.snap, None)


@pytest.mark.parametrize("action", INDEPENDENT_ACTIONS)
def test_independent_action_does_not_require_visual_evidence(action: Action) -> None:
    scene = Scene()
    scene.watch.changed_regions.add(TARGET)
    scene.watch.lost = True

    assert scene.turn.is_current(action, scene.snap, None)
    scene.stopped[0] = True
    assert not scene.turn.is_current(action, scene.snap, None)


def test_lost_evidence_rejects_before_or_during_final_capture() -> None:
    scene = Scene()
    scene.watch.lost = True

    assert not scene.turn.is_current(PRESS, scene.snap, None)
    assert scene.watch.region_checks == []
    fresh = Scene()
    fresh.watch.lose_on_check = True
    assert not fresh.turn.is_current(PRESS, fresh.snap, None)
    assert fresh.watch.lost


def test_stop_after_begin_rejects_even_independent_actions() -> None:
    scene = Scene()
    scene.stopped[0] = True

    assert not scene.turn.is_current(OPEN_APP, scene.snap, None)
    assert not scene.turn.is_current(PRESS, scene.snap, None)
    assert scene.watch.region_checks == []


@pytest.mark.parametrize(("action", "origin"), BAD_GEOMETRY)
def test_bad_geometry_or_untrusted_target_rejects(action: Action, origin: list[float] | None) -> None:
    scene = Scene()

    assert not scene.turn.is_current(action, scene.snap, origin)
    assert scene.watch.region_checks == []


@pytest.mark.parametrize("changed", CHANGED_IDENTITY)
def test_snapshot_identity_change_rejects_even_with_a_current_watch(changed: Snapshot) -> None:
    scene = Scene()

    assert not scene.turn.is_current(PRESS, changed, None)


def test_a_page_that_counts_in_its_own_title_keeps_its_identity() -> None:
    scene = Scene()

    assert scene.turn.is_current(PRESS, replace(scene.snap, window="(1) Board"), None)


def test_snapshot_content_change_with_same_identity_stays_current() -> None:
    scene = Scene()
    fresh = replace(scene.snap, texts=["new text"])

    assert scene.turn.is_current(PRESS, fresh, None)


def test_close_stops_the_watch_once_and_unarms_the_turn() -> None:
    scene = Scene()
    watch = scene.watch
    scene.turn.close()

    assert watch.closed == 1
    assert scene.turn.is_current(PRESS, scene.snap, None)
    scene.turn.close()
    assert watch.closed == 1


def test_begin_again_stops_the_previous_watch_and_checks_the_new_one() -> None:
    scene = Scene()
    first = scene.watch
    fresh = base_snapshot()
    new_view = view(number=8)
    scene.turn.begin(scene.screen, fresh, new_view)

    assert first.closed == 1
    assert len(scene.factory.watches) == 2
    assert scene.factory.calls[-1] == (scene.screen, take_context(fresh), new_view)
    assert scene.turn.is_current(PRESS, fresh, None)
    assert first.region_checks == []


def test_raising_stop_fails_closed_in_begin_and_is_current() -> None:
    mode, snap, initial, factory = ["raise"], base_snapshot(), view(), WatchFactory()

    def stop() -> bool:
        if mode[0] == "raise":
            raise RuntimeError("stop failed")
        return mode[0] == "stop"

    turn = VisualTurn(stop, factory)
    turn.begin(FakeScreen(), snap, initial)
    assert not factory.calls and not turn.is_current(PRESS, snap, None)
    mode[0] = "go"
    turn.begin(FakeScreen(), snap, initial)
    assert len(factory.watches) == 1
    mode[0] = "raise"
    assert not turn.is_current(PRESS, snap, None) and not turn.is_current(OPEN_APP, snap, None)
