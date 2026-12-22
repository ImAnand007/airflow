from __future__ import annotations

from dataclasses import replace

from runtime.actions import Action
from runtime.binding import Binding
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
TYPE = Action("type", target=2, text="Heading")
ENTER = Action("key", text="enter")
SELECT_ALL = Action("select", text="all")
FOCUS = Action("focus", target=2)


def editor(**overrides: object) -> Element:
    base = Element(2, "AXTextArea", "textarea", "Body", focused=True, handle="editor",
                   frame=list(EDITOR_FRAME), value="Sample body")

    return replace(base, **overrides)


def row() -> Element:
    return Element(1, "AXRow", "row", "Draft", handle="row", frame=[0.0, 0.0, 5.0, 5.0])


def view() -> View:
    thumbnail = Thumbnail(bytes([10]) * (WIDTH * HEIGHT), (WIDTH, HEIGHT), 1.0, "signature", 0.0)

    return View(7, FRAME, thumbnail)


class TurnScreen:
    captures = 0


class TurnWatch:
    def __init__(self) -> None:
        self.closed = 0
        self.lost, self.moves = False, True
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

    def moves_soon(self) -> bool:
        return self.moves

    def take_moved(self) -> bool:
        return self.moves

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
        self.watches: list[TurnWatch] = []

    def __call__(self, screen: object, context: object, initial: object) -> TurnWatch:
        watch = TurnWatch()
        self.watches.append(watch)

        return watch


class Scenario:
    def __init__(self, app: dict | None = None, element: Element | None = None,
                 binding: Binding | None = None) -> None:
        self.stopped = [False]
        self.streams = Streams()
        self.cache = ScreenCache(make_observer=self.streams)
        self.factory = WatchFactory()
        self.turn = VisualTurn(lambda: self.stopped[0], self.factory, self.cache)
        self.app = dict(app or APP)
        self.binding = binding or BINDING
        self.editor = element or editor()
        self.before = self.snapshot()
        self.turn.arm(self.before, self.cache)
        self.turn.begin(TurnScreen(), self.before, view())

    @property
    def watch(self) -> TurnWatch:
        return self.factory.watches[-1]

    def snapshot(self, editor_element: Element | None = None, app: dict | None = None,
                 elements: list[Element] | None = None, **overrides: object) -> Snapshot:
        app_state = dict(app or self.app)
        if elements is None:
            elements = [row(), editor_element if editor_element is not None else replace(self.editor)]
        overrides.setdefault("window", WINDOW)
        overrides.setdefault("binding", self.binding)
        snapshot = Snapshot(app=app_state, elements=elements, **overrides)
        record_revision(snapshot, self.cache.watch(app_state["pid"]))

        return snapshot


def typed(scenario: Scenario, action: Action = TYPE, value: str | None = None,
          element: Element | None = None, app: dict | None = None, **overrides: object) -> Snapshot:
    result = value if value is not None else (action.text or "") + scenario.editor.value
    after = scenario.snapshot(editor_element=element or replace(scenario.editor, value=result),
                              app=app, **overrides)
    scenario.turn.after_step(action, scenario.before, after)

    return after


def confirm(scenario: Scenario, action: Action, snapshot: Snapshot, fresh: Snapshot) -> Snapshot | None:
    scenario.watch.changed_regions.add(REGION)

    return scenario.turn.confirmed(action, snapshot, None, lambda: fresh)
