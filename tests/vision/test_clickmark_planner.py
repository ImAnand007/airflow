from __future__ import annotations

import base64
from io import BytesIO

import pytest
from PIL import Image

from runtime import clickmark, look, preferences, surface
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.fast import config
from runtime.frames.encode import DEFAULT_THUMBNAIL_LONGEST_EDGE, grayscale_thumbnail
from runtime.frames.gate import ChangeGate
from runtime.frames.policy import policy_for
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


class Scene:
    def __init__(self, snapshot: Snapshot) -> None:
        self.snapshot = snapshot
        self.image = Image.new("RGB", (1600, 1200), GRAY)
        self.frame = list(WINDOW)


class FakeScreen:
    def __init__(self, scene: Scene) -> None:
        self.scene = scene
        self.captures = 0

    def is_enabled(self) -> bool:
        return True

    def read(self) -> Snapshot | None:
        return self.scene.snapshot

    def capture(self, context: PictureContext) -> Captured | None:
        self.captures += 1
        return Captured(self.scene.image, self.scene.frame.copy(), self)

    def is_safe_text(self, captured: Captured) -> bool:
        return True


class SteadyWatch:
    def changed_since(self, mark: int) -> bool:
        return False


class ChangingWatch(SteadyWatch):
    def changed_since(self, mark: int) -> bool:
        return True


def element(frame: list[float]) -> Element:
    return Element(1, "AXImage", surface.SURFACE_KIND, surface.surface_label(frame),
                   frame=list(frame), handle="canvas", in_web=True)


def snapshot(binding: Binding = BINDING) -> Snapshot:
    return Snapshot(app=APP, window="Board", binding=binding, elements=[element(SURFACE_FRAME)])


def request_for(screen: FakeScreen) -> look.PictureRequest:
    return look.PictureRequest(screen, PictureBudget())


def taken(request: look.PictureRequest, snap: Snapshot) -> look.Picture:
    picture = request.take(snap)
    assert picture is not None
    return picture


def with_click(scene: Scene, line: str = "press #1 317 183") -> tuple[FakeScreen, look.PictureRequest]:
    screen = FakeScreen(scene)
    request = request_for(screen)
    first = taken(request, scene.snapshot)
    assert request.remember_click(scene.snapshot, first, clickmark.for_action(parse_line(line)))
    return screen, request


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


def test_a_speculative_take_does_not_consume_the_pending_click() -> None:
    scene = Scene(snapshot())
    screen, request = with_click(scene)

    speculative = taken(request, scene.snapshot)
    final = taken(request, scene.snapshot)
    marked = request.for_planner(scene.snapshot, final)

    assert not speculative.is_click_marked and not final.is_click_marked
    assert marked.is_click_marked and peak_contrast(decoded(marked), CLICK) > 80
    assert screen.captures == 3


def test_a_stale_reuse_take_does_not_consume_the_pending_click() -> None:
    scene = Scene(snapshot())
    screen = FakeScreen(scene)
    request = request_for(screen)
    first = request.take_reusing(scene.snapshot, (SteadyWatch(), 0))
    assert first is not None and request.remember_click(
        scene.snapshot, first, clickmark.for_action(parse_line("press #1 317 183")))

    fresh = request.take_reusing(scene.snapshot, (ChangingWatch(), 0))
    assert fresh is not None and fresh is not first and not fresh.is_click_marked
    marked = request.for_planner(scene.snapshot, fresh)

    assert marked.is_click_marked and peak_contrast(decoded(marked), CLICK) > 80
    assert screen.captures == 2


def test_a_reused_picture_is_marked_only_on_the_planner_copy_without_retaking() -> None:
    scene = Scene(snapshot())
    screen = FakeScreen(scene)
    request = look.PictureRequest(screen, PictureBudget(1))
    heard = (SteadyWatch(), 0)
    first = request.take_reusing(scene.snapshot, heard)
    assert first is not None and request.budget.is_spent and request.remember_click(
        scene.snapshot, first, clickmark.for_action(parse_line("press #1 317 183")))

    again = request.take_reusing(scene.snapshot, heard)
    assert again is first and not again.is_click_marked
    marked = request.for_planner(scene.snapshot, again)

    assert marked is not again and marked.is_click_marked and marked.width == first.width
    assert not again.is_click_marked and again.data_url != marked.data_url
    assert screen.captures == 1


def test_the_pending_click_is_consumed_by_one_planner_copy() -> None:
    scene = Scene(snapshot())
    screen, request = with_click(scene)
    first = taken(request, scene.snapshot)

    marked = request.for_planner(scene.snapshot, first)
    again = request.for_planner(scene.snapshot, first)

    assert marked.is_click_marked and again is first and not again.is_click_marked
    assert screen.captures == 2


def test_the_planner_copy_leaves_the_local_original_unmarked_and_keeps_its_preview() -> None:
    scene = Scene(snapshot())
    screen, request = with_click(scene)
    original = taken(request, scene.snapshot)
    before = original.data_url

    marked = request.for_planner(scene.snapshot, original)

    assert marked is not original and marked.is_click_marked
    assert not original.is_click_marked and original.data_url == before
    assert original.preview is not None and original.preview.source == before
    assert marked.preview is not None and marked.preview.source == marked.data_url
    assert marked.preview.thumbnail == original.preview.thumbnail
    assert marked.preview.colors == original.preview.colors
    assert marked.geometry == original.geometry and screen.captures == 2


def test_a_pending_click_does_not_change_what_the_local_change_gate_sees() -> None:
    scene = Scene(snapshot())
    screen, request = with_click(scene)
    first = taken(request, scene.snapshot)
    second = taken(request, scene.snapshot)
    gate = ChangeGate(policy_for())

    kept = gate.decide(grayscale_thumbnail(decoded(first), DEFAULT_THUMBNAIL_LONGEST_EDGE, 0.0))
    after = gate.decide(grayscale_thumbnail(decoded(second), DEFAULT_THUMBNAIL_LONGEST_EDGE, 0.0))

    assert kept.should_keep and not after.should_keep
    assert first.data_url == second.data_url and screen.captures == 3


def test_closing_the_request_clears_the_pending_click() -> None:
    scene = Scene(snapshot())
    screen, request = with_click(scene)
    first = taken(request, scene.snapshot)

    request.close()
    unmarked = request.for_planner(scene.snapshot, first)

    assert unmarked is first and not unmarked.is_click_marked
    assert screen.captures == 2


def test_only_the_latest_point_click_is_marked() -> None:
    scene = Scene(snapshot())
    screen, request = with_click(scene)
    first = taken(request, scene.snapshot)
    request.remember_click(scene.snapshot, first, clickmark.for_action(parse_line("open #1 137 117")))

    marked = request.for_planner(scene.snapshot, taken(request, scene.snapshot))

    image = decoded(marked)
    assert peak_contrast(image, SECOND_CLICK) > 80 and peak_contrast(image, CLICK) < 80


def test_a_click_outside_the_next_crop_is_not_marked_and_is_consumed() -> None:
    scene = Scene(snapshot())
    screen, request = with_click(scene, "press #1 10 10")
    screen.scene = Scene(Snapshot(app=APP, window="Board", binding=BINDING,
                                  elements=[element(SHOWN_FRAME)]))

    outside = request.for_planner(screen.scene.snapshot, taken(request, screen.scene.snapshot))
    screen.scene = scene
    unmarked = request.for_planner(scene.snapshot, taken(request, scene.snapshot))

    assert not outside.is_click_marked and not unmarked.is_click_marked


def test_a_click_is_not_applied_once_the_page_becomes_private(tmp_path) -> None:
    scene = Scene(snapshot())
    screen = FakeScreen(scene)
    request = request_for(screen)
    first = taken(request, scene.snapshot)
    assert request.remember_click(scene.snapshot, first, clickmark.for_action(parse_line("press #1 317 183")))
    preferences.save(preferences.Preferences(private_sites=("board.example.org",)), str(tmp_path / "settings.json"))

    planner = request.for_planner(scene.snapshot, first)

    assert planner is first and not planner.is_click_marked and screen.captures == 1
