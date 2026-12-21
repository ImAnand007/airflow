from __future__ import annotations

import base64
from collections.abc import Callable
from io import BytesIO

import pytest
from PIL import Image

from runtime import clickmark, look, preferences, surface
from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.fast import config
from runtime.picturebudget import PictureBudget, PictureContext
from runtime.picturescreen import Captured

WINDOW = [40.0, 30.0, 800.0, 600.0]
SURFACE_FRAME = [100.0, 100.0, 600.0, 400.0]
SHOWN_FRAME = [400.0, 100.0, 600.0, 400.0]
APP = {"name": "Board", "bundle_id": "org.example.board", "pid": 7}
BINDING = Binding("window", (0,), "page", "https://board.example.org/")
GRAY = (128, 128, 128)
CLICK = (317, 183)
SECOND_CLICK = (137, 117)
WHOLE_WINDOW_CLICK = (377, 253)


class Scene:
    def __init__(self, snapshot: Snapshot, image: Image.Image | None = None, frame: list[float] | None = None):
        self.snapshot = snapshot
        self.image = image if image is not None else Image.new("RGB", (1600, 1200), GRAY)
        self.frame = list(frame if frame is not None else WINDOW)


class FakeScreen:
    def __init__(self, scene: Scene) -> None:
        self.scene = scene
        self.captures = 0
        self.sample_point: tuple[int, int] | None = None
        self.ocr_samples: list[tuple[int, int, int]] = []
        self.saw_raw_image = False

    def is_enabled(self) -> bool:
        return True

    def read(self) -> Snapshot | None:
        return self.scene.snapshot

    def capture(self, context: PictureContext) -> Captured | None:
        self.captures += 1
        return Captured(self.scene.image, self.scene.frame.copy(), self)

    def is_safe_text(self, captured: Captured) -> bool:
        self.saw_raw_image = captured.image is self.scene.image
        if self.sample_point is not None:
            self.ocr_samples.append(captured.image.getpixel(self.sample_point))
        return True


class GrabScreen:
    def __init__(self, scene: Scene) -> None:
        self.scene = scene
        self.grabs = 0

    def is_enabled(self) -> bool:
        return True

    def read(self) -> Snapshot | None:
        return self.scene.snapshot

    def grab(self, context: PictureContext) -> tuple[object, list[float]]:
        self.grabs += 1
        return self.scene.image, self.scene.frame.copy()


def surface_element(frame: list[float]) -> Element:
    return Element(1, "AXImage", surface.SURFACE_KIND, surface.surface_label(frame),
                   frame=list(frame), handle="canvas", in_web=True)


def canvas() -> Element:
    return surface_element(SURFACE_FRAME)


def button() -> Element:
    return Element(2, "AXButton", "button", "Tool", frame=[50.0, 50.0, 30.0, 30.0], handle="button")


def snapshot(*elements: Element, **changes: object) -> Snapshot:
    app = {**APP, "pid": changes.get("pid", APP["pid"]), "bundle_id": changes.get("bundle_id", APP["bundle_id"])}
    return Snapshot(app=app, window=str(changes.get("window", "Board")),
                    binding=changes.get("binding", BINDING), elements=list(elements))


def request_for(screen: FakeScreen) -> look.PictureRequest:
    return look.PictureRequest(screen, PictureBudget())


def with_click(scene: Scene, line: str = "press #1 317 183") -> tuple[FakeScreen, look.PictureRequest]:
    screen = FakeScreen(scene)
    request = request_for(screen)
    first = request.take(scene.snapshot)
    assert first is not None and not first.is_click_marked
    assert request.remember_click(scene.snapshot, first, clickmark.for_action(parse_line(line)))
    return screen, request


def rendered(screen: FakeScreen, snap: Snapshot) -> look.Picture:
    picture = request_for(screen).take(snap)
    assert picture is not None
    return picture


def decoded(picture: look.Picture) -> Image.Image:
    encoded = base64.b64decode(picture.data_url.partition(",")[2], validate=True)
    with Image.open(BytesIO(encoded)) as image:
        return image.convert("RGB")


def peak_contrast(image: Image.Image, center: tuple[int, int], radius: int = 15) -> int:
    x, y = center
    return max(abs(channel - GRAY[0])
               for across in range(max(0, x - radius), min(image.width, x + radius + 1))
               for down in range(max(0, y - radius), min(image.height, y + radius + 1))
               for channel in image.getpixel((across, down)))


@pytest.fixture(autouse=True)
def clean_looking(monkeypatch: pytest.MonkeyPatch):
    preferences.reset()
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})
    yield
    preferences.reset()


def test_the_ring_is_small_high_contrast_and_leaves_its_center_transparent() -> None:
    before = Image.new("RGB", (80, 80), GRAY)
    image = before.copy()

    clickmark.draw_ring(image, (40, 40))

    for across in range(-5, 6):
        for down in range(-5, 6):
            assert image.getpixel((40 + across, 40 + down)) == before.getpixel((40 + across, 40 + down))
    assert image.getpixel((52, 40)) == (255, 255, 255)
    assert max(image.getpixel((53, 40))) < 60
    assert all(image.getpixel(point) == before.getpixel(point) for point in ((70, 40), (40, 70)))


def test_a_remembered_click_marks_the_next_picture_and_tells_the_planner() -> None:
    scene = Scene(snapshot(canvas()))
    screen, request = with_click(scene)
    screen.scene = Scene(snapshot(canvas(), button()))

    second = request.take(screen.scene.snapshot)

    assert second is not None and second.is_click_marked
    assert clickmark.CLICK_HINT in second.note()
    assert peak_contrast(decoded(second), CLICK) > 80
    assert screen.captures == 2


def test_an_unmarked_picture_keeps_its_exact_note_and_pixels() -> None:
    scene = Scene(snapshot(canvas()))
    screen = FakeScreen(scene)
    raw_before = scene.image.tobytes()

    picture = rendered(screen, scene.snapshot)

    assert not picture.is_click_marked
    assert picture.note() == (
        "The attached picture shows element #1 as it is now, 600 points wide and 400 high. The red numbers on its "
        "top and left edges count points from its top-left corner, and a faint line crosses it every 50 points: "
        "read a place off them and act on it with press #1 x y, open #1 x y, menu #1 x y or drag #1 x1 y1 x2 y2.")
    assert peak_contrast(decoded(picture), CLICK) < 80
    assert screen.captures == 1
    assert scene.image.tobytes() == raw_before
    assert picture.geometry == clickmark.PictureGeometry(tuple(SURFACE_FRAME), tuple(WINDOW), 2.0)


def test_a_click_is_translated_when_the_next_picture_shows_the_whole_window() -> None:
    scene = Scene(snapshot(canvas()))
    screen, request = with_click(scene)
    screen.scene = Scene(snapshot(button()))

    second = request.take(screen.scene.snapshot)

    assert second is not None and second.is_click_marked
    assert (second.width, second.height) == (800, 600)
    image = decoded(second)
    assert peak_contrast(image, WHOLE_WINDOW_CLICK) > 80
    assert peak_contrast(image, CLICK) < 40


def test_only_the_latest_point_click_is_marked() -> None:
    scene = Scene(snapshot(canvas()))
    screen = FakeScreen(scene)
    request = request_for(screen)
    first = request.take(scene.snapshot)
    assert first is not None
    request.remember_click(scene.snapshot, first, clickmark.for_action(parse_line("press #1 317 183")))
    request.remember_click(scene.snapshot, first, clickmark.for_action(parse_line("open #1 137 117")))

    second = request.take(scene.snapshot)

    assert second is not None and second.is_click_marked
    image = decoded(second)
    assert peak_contrast(image, SECOND_CLICK) > 80
    assert peak_contrast(image, CLICK) < 80


@pytest.mark.parametrize("next_scene", [
    lambda: Scene(snapshot(canvas(), pid=8)),
    lambda: Scene(snapshot(canvas(), bundle_id="org.example.other")),
    lambda: Scene(snapshot(canvas(), window="Other")),
    lambda: Scene(snapshot(canvas(), binding=Binding("window", (0,), "page", "https://board.example.org/other"))),
    lambda: Scene(snapshot(canvas(), binding=Binding("other-window", (0,), "page", "https://board.example.org/"))),
    lambda: Scene(snapshot(canvas()), frame=[41.0, 30.0, 800.0, 600.0]),
    lambda: Scene(snapshot(canvas()), frame=[40.0, 30.0, 801.0, 600.0]),
    lambda: Scene(snapshot(canvas()), image=Image.new("RGB", (800, 600), GRAY)),
])
def test_a_mismatched_identity_geometry_or_scale_invalidates_the_click(next_scene: Callable[[], Scene]) -> None:
    scene = Scene(snapshot(canvas()))
    screen, request = with_click(scene)
    screen.scene = next_scene()

    mismatched = request.take(screen.scene.snapshot)
    screen.scene = scene
    after = request.take(scene.snapshot)

    assert mismatched is not None and not mismatched.is_click_marked
    assert after is not None and not after.is_click_marked


def test_a_click_outside_the_next_crop_is_not_marked_and_is_consumed() -> None:
    scene = Scene(snapshot(canvas()))
    screen, request = with_click(scene, "press #1 10 10")
    screen.scene = Scene(snapshot(surface_element(SHOWN_FRAME)))

    moved = request.take(screen.scene.snapshot)
    screen.scene = scene
    after = request.take(scene.snapshot)

    assert moved is not None and not moved.is_click_marked
    assert after is not None and not after.is_click_marked


def test_only_press_open_and_menu_points_are_remembered() -> None:
    scene = Scene(snapshot(canvas()))
    screen = FakeScreen(scene)
    request = request_for(screen)
    first = request.take(scene.snapshot)
    assert first is not None
    assert all(clickmark.for_action(parse_line(line)) is None for line in ("drag #1 317 183 330 190", "press #1"))
    assert clickmark.for_action(Action("open", target=1, start=(10, 20))) == clickmark.PointClick("open", (10.0, 20.0))

    request.remember_click(scene.snapshot, first, clickmark.for_action(parse_line("press #1 317 183")))
    assert request.remember_click(scene.snapshot, first, None) is False
    second = request.take(scene.snapshot)

    assert second is not None and not second.is_click_marked


def test_preview_change_detection_and_safety_ocr_see_unmarked_pixels() -> None:
    baseline_scene = Scene(snapshot(canvas()))
    baseline = rendered(FakeScreen(baseline_scene), baseline_scene.snapshot)
    scene = Scene(snapshot(canvas()))
    raw_before = scene.image.tobytes()
    screen, request = with_click(scene)
    screen.sample_point = (754, 506)

    marked = request.take(scene.snapshot)

    assert marked is not None and marked.is_click_marked
    assert marked.preview is not None and baseline.preview is not None
    assert marked.preview.source == marked.data_url and marked.data_url != baseline.data_url
    assert (marked.preview.original, marked.preview.size, marked.preview.extent) == (
        baseline.preview.original, baseline.preview.size, baseline.preview.extent)
    assert marked.preview.colors == baseline.preview.colors
    assert marked.preview.thumbnail == baseline.preview.thumbnail
    assert scene.image.tobytes() == raw_before
    assert screen.saw_raw_image and screen.ocr_samples == [GRAY]
    assert screen.captures == 2


def test_the_grabbed_path_also_marks_the_next_matching_picture() -> None:
    scene = Scene(snapshot(canvas()))
    screen = GrabScreen(scene)
    request = request_for(screen)
    first = request.take(scene.snapshot)
    assert first is not None and not first.is_click_marked
    request.remember_click(scene.snapshot, first, clickmark.for_action(parse_line("menu #1 317 183")))

    second = request.take(scene.snapshot)

    assert second is not None and second.is_click_marked
    assert peak_contrast(decoded(second), CLICK) > 80
    assert screen.grabs == 2
