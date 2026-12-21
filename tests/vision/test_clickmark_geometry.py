from __future__ import annotations

import math
from dataclasses import dataclass, replace

import pytest
from PIL import Image

from runtime import clickmark, look, preferences, surface
from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.fast import config
from runtime.host import ocrbridge
from runtime.picturebudget import PictureBudget, take_context
from runtime.pictureencoding import Picture, capture_scale
from runtime.picturescreen import Captured

WINDOW = [40.0, 30.0, 800.0, 600.0]
SURFACE_FRAME = [100.0, 100.0, 600.0, 400.0]
APP = {"name": "Board", "bundle_id": "org.example.board", "pid": 7}
BINDING = Binding("window", (0,), "page", "https://board.example.org/")
GRAY = (128, 128, 128)


@dataclass(frozen=True)
class FakeNativeImage:
    width: int
    height: int


class FakeQuartz:
    def __init__(self) -> None:
        self.width_requests: list[object] = []

    def CGImageGetWidth(self, image: object) -> int:
        self.width_requests.append(image)
        if not isinstance(image, FakeNativeImage):
            raise TypeError("not a native image")

        return image.width

    def CGImageGetHeight(self, image: object) -> int:
        if not isinstance(image, FakeNativeImage):
            raise TypeError("not a native image")

        return image.height


class Scene:
    def __init__(self, snapshot: Snapshot) -> None:
        self.snapshot = snapshot
        self.image = Image.new("RGB", (1600, 1200), GRAY)
        self.frame = list(WINDOW)


class FakeScreen:
    def __init__(self, scene: Scene) -> None:
        self.scene = scene

    def is_enabled(self) -> bool:
        return True

    def read(self) -> Snapshot | None:
        return self.scene.snapshot

    def capture(self, context: object) -> Captured | None:
        return Captured(self.scene.image, self.scene.frame.copy(), self)

    def is_safe_text(self, captured: Captured) -> bool:
        return True


def element(identifier: int = 1, role: str = "AXImage", label: str = "canvas",
            frame: list[float] | None = None) -> Element:
    frame = list(frame if frame is not None else SURFACE_FRAME)
    kind = surface.SURFACE_KIND if role == "AXImage" else "button"
    return Element(identifier, role, kind, label, frame=frame, handle=f"handle-{identifier}", in_web=True)


def snapshot(*elements: Element) -> Snapshot:
    return Snapshot(app=APP, window="Board", binding=BINDING, elements=list(elements))


def request_for(scene: Scene) -> tuple[FakeScreen, look.PictureRequest]:
    screen = FakeScreen(scene)
    return screen, look.PictureRequest(screen, PictureBudget())


def taken(request: look.PictureRequest, snap: Snapshot) -> look.Picture:
    picture = request.take(snap)
    assert picture is not None
    return picture


def context_of(snap: Snapshot):
    context = take_context(snap)
    assert context is not None
    return context


@pytest.fixture(autouse=True)
def clean_looking(monkeypatch: pytest.MonkeyPatch):
    preferences.reset()
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})
    yield
    preferences.reset()


def test_a_click_on_another_element_is_not_marked() -> None:
    scene = Scene(snapshot(element(), element(2, "AXButton", "Tool", [50.0, 50.0, 30.0, 30.0])))
    _, request = request_for(scene)
    first = taken(request, scene.snapshot)
    click = clickmark.for_action(parse_line("press #2 317 183"))

    assert click is not None and click.target == 2
    assert not request.remember_click(scene.snapshot, first, click)
    second = taken(request, scene.snapshot)
    planner = request.for_planner(scene.snapshot, second)

    assert planner is second and not planner.is_click_marked


def test_a_point_click_without_an_action_target_fails_closed() -> None:
    scene = Scene(snapshot(element()))
    _, request = request_for(scene)
    first = taken(request, scene.snapshot)

    assert clickmark.for_action(Action("open", start=(10, 20))) is None
    assert clickmark.for_picture(scene.snapshot, first, clickmark.PointClick("open", (10.0, 20.0))) is None


def test_clearing_a_pending_click_accepts_missing_snapshot_and_picture() -> None:
    assert clickmark.for_picture(None, None, None) is None


def test_an_uncertain_scale_cannot_be_remembered_or_placed() -> None:
    snap = snapshot(element())
    scene = Scene(snap)
    _, request = request_for(scene)
    first = taken(request, snap)
    geometry = clickmark.PictureGeometry(tuple(SURFACE_FRAME), tuple(WINDOW), None)
    uncertain = replace(first, geometry=geometry)
    click = clickmark.for_action(parse_line("press #1 317 183"))

    assert clickmark.for_picture(snap, uncertain, click) is None
    assert not request.remember_click(snap, uncertain, click)
    mark = clickmark.ClickMark(context_of(snap), geometry, "press", (417.0, 283.0))
    assert clickmark.mark_spot(mark, geometry, (600, 400)) is None


@pytest.mark.parametrize("geometry", [
    clickmark.PictureGeometry((math.nan, 100.0, 600.0, 400.0), tuple(WINDOW), 2.0),
    clickmark.PictureGeometry(tuple(SURFACE_FRAME), (40.0, 30.0, math.inf, 600.0), 2.0),
    clickmark.PictureGeometry(tuple(SURFACE_FRAME), tuple(WINDOW), 0.0),
    clickmark.PictureGeometry(tuple(SURFACE_FRAME), tuple(WINDOW), -2.0),
    clickmark.PictureGeometry(tuple(SURFACE_FRAME), tuple(WINDOW), math.inf),
])
def test_uncertain_geometry_never_places_a_click(geometry: clickmark.PictureGeometry) -> None:
    snap = snapshot(element())
    mark = clickmark.ClickMark(context_of(snap), geometry, "press", (417.0, 283.0))

    assert clickmark.mark_spot(mark, geometry, (600, 400)) is None


def test_capture_scale_reads_cgimage_dimensions_through_the_host_abstraction() -> None:
    quartz = FakeQuartz()
    image = FakeNativeImage(1600, 1200)
    graphics = ocrbridge.QuartzOcrGraphics(quartz=quartz)

    assert capture_scale(image, WINDOW, graphics=graphics) == 2.0
    assert quartz.width_requests == [image]


@pytest.mark.parametrize("image", [FakeNativeImage(0, 1200), FakeNativeImage(1600, 0), object()])
def test_capture_scale_rejects_unsupported_or_empty_native_dimensions(image: object) -> None:
    quartz = FakeQuartz()
    graphics = ocrbridge.QuartzOcrGraphics(quartz=quartz)

    assert capture_scale(image, WINDOW, graphics=graphics) is None


def test_capture_scale_rejects_a_host_failure_and_invalid_window() -> None:
    class BrokenQuartz:
        def CGImageGetWidth(self, image: object) -> int:
            raise TypeError("not a native image")

        def CGImageGetHeight(self, image: object) -> int:
            raise TypeError("not a native image")

    graphics = ocrbridge.QuartzOcrGraphics(quartz=BrokenQuartz())

    assert capture_scale(object(), WINDOW, graphics=graphics) is None
    assert capture_scale(FakeNativeImage(1600, 1200), [40.0, 30.0, 0.0, 600.0], graphics=graphics) is None


def test_a_marked_planner_copy_keeps_the_local_picture_unmarked() -> None:
    snap = snapshot(element())
    scene = Scene(snap)
    _, request = request_for(scene)
    first = taken(request, snap)
    click = clickmark.for_action(parse_line("press #1 317 183"))
    assert request.remember_click(snap, first, click)
    original_data = first.data_url
    original_note = first.note()

    marked = request.for_planner(snap, first)

    assert marked is not first and marked.is_click_marked
    assert not first.is_click_marked and first.data_url == original_data and first.note() == original_note
    assert first.preview is not None and first.preview.source == original_data
