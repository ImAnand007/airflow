from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.binding import Binding
from runtime.desktopstate import NotificationMetadata
from runtime.desktopstate.guard import record_revision
from runtime.frames.schema import Thumbnail
from runtime.perception.schema import Region, View
from runtime.perception.turn import VisualTurn
from runtime.screencache import ScreenCache
from runtime.snapshot import Element, Snapshot
from tests.support.revisions import Streams

APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 3}
BINDING = Binding("notes")
WINDOW = "Notes"
EDITOR_FRAME = [10.0, 10.0, 20.0, 10.0]
REGION: Region = (10.0, 10.0, 20.0, 10.0)
WIDTH, HEIGHT = 40, 20
FRAME = (0.0, 0.0, float(WIDTH), float(HEIGHT))
TYPE = Action("type", target=2, text=" sample")
ENTER = Action("key", text="enter")
SELECT_ALL = Action("select", text="all")
FOCUS = Action("focus", target=2)


def editor(**overrides: object) -> Element:
    base = Element(2, "AXTextArea", "textarea", "Body", focused=True, handle="editor",
                   frame=list(EDITOR_FRAME), value="draft")

    return replace(base, **overrides)


def row() -> Element:
    return Element(1, "AXRow", "row", "Draft", handle="row", frame=[0.0, 0.0, 5.0, 5.0])


def view() -> View:
    thumbnail = Thumbnail(bytes([10]) * (WIDTH * HEIGHT), (WIDTH, HEIGHT), 1.0, "signature", 0.0)

    return View(7, FRAME, thumbnail)


class FakeScreen:
    captures = 0


class FakeWatch:
    def __init__(self) -> None:
        self.closed = 0
        self.lost = False
        self.only_caret_result = False
        self.stable_result = True
        self.changed_regions: set[Region] = set()
        self.region_checks: list[tuple[Region, ...]] = []
        self.caret_regions: list[Region] = []
        self.stable_regions: list[Region] = []

    def is_current(self, regions: tuple[Region, ...]) -> bool:
        self.region_checks.append(regions)
        if self.lost:
            return False

        return all(region not in self.changed_regions for region in regions)

    def has_changed(self) -> bool:
        return bool(self.changed_regions) or self.lost

    def is_lost(self) -> bool:
        return self.lost

    def only_caret(self, region: Region) -> bool:
        self.caret_regions.append(region)

        return self.only_caret_result and not self.lost

    def stable_region(self, region: Region, verify: object) -> bool:
        self.stable_regions.append(region)
        verified = bool(verify()) if callable(verify) else False

        return verified and self.stable_result and not self.lost

    def close(self) -> None:
        self.closed += 1


class WatchFactory:
    def __init__(self) -> None:
        self.watches: list[FakeWatch] = []

    def __call__(self, screen: object, context: object, initial: object) -> FakeWatch:
        watch = FakeWatch()
        self.watches.append(watch)

        return watch


class Scenario:
    def __init__(self, app: dict | None = None, element: Element | None = None) -> None:
        self.stopped = [False]
        self.streams = Streams()
        self.cache = ScreenCache(make_observer=self.streams)
        self.factory = WatchFactory()
        self.turn = VisualTurn(lambda: self.stopped[0], self.factory, self.cache)
        self.app = dict(app or APP)
        self.editor = element or editor()
        self.before = self.snapshot()
        self.turn.arm(self.before, self.cache)
        self.turn.begin(FakeScreen(), self.before, view())

    @property
    def watch(self) -> FakeWatch:
        return self.factory.watches[-1]

    def snapshot(self, editor_element: Element | None = None, app: dict | None = None,
                 elements: list[Element] | None = None, **overrides: object) -> Snapshot:
        app_state = dict(app or self.app)
        if elements is None:
            elements = [row(), editor_element if editor_element is not None else replace(self.editor)]
        overrides.setdefault("window", WINDOW)
        overrides.setdefault("binding", BINDING)
        snapshot = Snapshot(app=app_state, elements=elements, **overrides)
        record_revision(snapshot, self.cache.watch(app_state["pid"]))

        return snapshot


def typed(scenario: Scenario, action: Action = TYPE, value: str = "draft sample",
          element: Element | None = None, app: dict | None = None, **overrides: object) -> Snapshot:
    after = scenario.snapshot(editor_element=element or replace(scenario.editor, value=value),
                              app=app, **overrides)
    scenario.turn.after_step(action, scenario.before, after)

    return after


def confirm(scenario: Scenario, action: Action, snapshot: Snapshot, fresh: Snapshot) -> Snapshot | None:
    scenario.watch.changed_regions.add(REGION)

    return scenario.turn.confirmed(action, snapshot, None, lambda: fresh)


def test_enter_after_verified_native_edit_uses_a_stable_region_refresh() -> None:
    scenario = Scenario()
    after = typed(scenario)
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="draft sample"))

    confirmed = confirm(scenario, ENTER, after, fresh)

    assert confirmed is fresh
    assert scenario.watch.stable_regions == [REGION]


@pytest.mark.parametrize("action", [SELECT_ALL, FOCUS])
def test_editor_follow_up_after_verified_edit_uses_a_strict_content_refresh(action: Action) -> None:
    scenario = Scenario()
    after = typed(scenario)
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="draft sample"))

    confirmed = confirm(scenario, action, after, fresh)

    assert confirmed is fresh
    assert scenario.watch.stable_regions == [REGION]


@pytest.mark.parametrize("action", [SELECT_ALL, FOCUS])
def test_editor_follow_up_with_a_proven_caret_blink_uses_the_caret_recheck(action: Action) -> None:
    scenario = Scenario()
    scenario.watch.only_caret_result = True
    after = scenario.snapshot(editor_element=replace(scenario.editor, value="draft"))
    scenario.turn.after_step(TYPE, scenario.before, after)
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="draft"))

    confirmed = confirm(scenario, action, after, fresh)

    assert confirmed is fresh
    assert scenario.watch.stable_regions == []
    assert REGION in scenario.watch.caret_regions


def test_enter_after_a_content_notification_still_uses_a_strict_refresh() -> None:
    scenario = Scenario()
    after = typed(scenario)
    scenario.streams.latest().emit("AXValueChanged", NotificationMetadata(window=WINDOW))
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="draft sample"))

    confirmed = confirm(scenario, ENTER, after, fresh)

    assert confirmed is fresh


@pytest.mark.parametrize(("previous", "action_text", "result"), [
    ("draft note", " sample", "draft sample note"),
    ("draft", " sample", "draft sample"),
    ("draft", "dr", "drdraft"),
    ("hello world", "big ", "hello big world"),
])
def test_edit_readback_accepts_an_exact_insertion(previous: str, action_text: str, result: str) -> None:
    scenario = Scenario(element=editor(value=previous))
    action = Action("type", target=2, text=action_text)
    after = typed(scenario, action, result)

    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value=result))
    confirmed = confirm(scenario, ENTER, after, fresh)

    assert confirmed is not None


@pytest.mark.parametrize(("previous", "action_text", "result"), [
    ("draft", " sample", "unrelated"),
    ("draft", " sample", "draft sample!"),
    ("draft note", " big", "draft big note!"),
    ("draft", " sample", "draft samp"),
    ("draft", " ", "draft!"),
    ("x" * 75, " sample", "x" * 75 + " sample"),
])
def test_enter_rejects_a_missing_or_inexact_edit_readback(previous: str, action_text: str, result: str) -> None:
    scenario = Scenario(element=editor(value=previous))
    action = Action("type", target=2, text=action_text)
    after = typed(scenario, action, result)
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value=result))

    confirmed = confirm(scenario, ENTER, after, fresh)

    assert confirmed is None
    assert scenario.watch.stable_regions == []


def test_enter_requires_edit_readback_before_the_stable_refresh() -> None:
    scenario = Scenario(element=editor(value="draft sample"))
    snapshot = scenario.snapshot()
    fresh = scenario.snapshot()

    confirmed = confirm(scenario, ENTER, snapshot, fresh)

    assert confirmed is None
    assert scenario.watch.stable_regions == []


def test_enter_rejects_a_failed_stable_region_double_check() -> None:
    scenario = Scenario()
    after = typed(scenario)
    scenario.watch.stable_result = False
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="draft sample"))

    confirmed = confirm(scenario, ENTER, after, fresh)

    assert confirmed is None


def test_enter_rejects_a_structural_change_after_after_step() -> None:
    scenario = Scenario()
    after = typed(scenario)
    scenario.streams.latest().emit("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="draft sample"))

    confirmed = confirm(scenario, ENTER, after, fresh)

    assert confirmed is None


def test_enter_rejects_a_structural_change_during_the_fresh_read() -> None:
    scenario = Scenario()
    after = typed(scenario)
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="draft sample"))
    scenario.watch.changed_regions.add(REGION)

    def read() -> Snapshot:
        scenario.streams.latest().emit("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))

        return fresh

    confirmed = scenario.turn.confirmed(ENTER, after, None, read)

    assert confirmed is None


def test_enter_rejects_a_stop_during_the_fresh_read() -> None:
    scenario = Scenario()
    after = typed(scenario)
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="draft sample"))
    scenario.watch.changed_regions.add(REGION)

    def read() -> Snapshot:
        scenario.stopped[0] = True

        return fresh

    confirmed = scenario.turn.confirmed(ENTER, after, None, read)

    assert confirmed is None
