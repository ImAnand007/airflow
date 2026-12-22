from __future__ import annotations

from dataclasses import replace

from PIL import Image

from runtime import clickmark, clicktrail, look
from runtime.actions import parse_line
from runtime.binding import Binding
from runtime.perception.regions import INDEPENDENT_VERBS, regions_for
from runtime.snapshot import Snapshot

from .test_clickmark_planner import APP, FakeScreen, Scene, decoded, request_for, snapshot, taken

FIRST, SECOND = (317, 183), (137, 117)
RED, BLUE = (200, 30, 30), (30, 30, 200)


def painted(color: tuple[int, int, int]) -> Image.Image:
    return Image.new("RGB", (1600, 1200), color)


def click(request: look.PictureRequest, scene: Scene, point: tuple[int, int], after: Image.Image) -> look.Picture:
    """Click a point, let the window show something else, and give the picture the planner gets next."""
    before = taken(request, scene.snapshot)
    request.remember_click(scene.snapshot, before, clickmark.for_action(parse_line(f"press #1 {point[0]} {point[1]}")))
    scene.image = after

    return request.for_planner(scene.snapshot, taken(request, scene.snapshot))


def is_like(found: tuple[int, int, int], wanted: tuple[int, int, int]) -> bool:
    return all(abs(one - other) < 40 for one, other in zip(found, wanted, strict=True))


def test_clicks_on_new_places_send_the_window_alone() -> None:
    scene = Scene(snapshot())
    request = request_for(FakeScreen(scene))

    click(request, scene, FIRST, painted(RED))
    second = click(request, scene, SECOND, painted(BLUE))

    assert not second.has_trail and decoded(second).height == second.height
    assert not clicktrail.is_told([second.note()])


def test_a_return_to_a_place_brings_what_each_click_showed_under_the_window() -> None:
    scene = Scene(snapshot())
    request = request_for(FakeScreen(scene))
    click(request, scene, FIRST, painted(RED))
    click(request, scene, SECOND, painted(BLUE))

    back = click(request, scene, FIRST, painted((128, 128, 128)))

    image, row = decoded(back), back.height + clicktrail.CAPTION_HEIGHT + 20
    assert back.has_trail and image.height > back.height
    assert is_like(image.getpixel((30, row)), RED)
    assert is_like(image.getpixel((30 + clicktrail.TILE_SIZE[0] + clicktrail.GAP, row)), BLUE)
    assert f"{back.width} points wide and {back.height} high" in back.note() and clicktrail.is_told([back.note()])


def test_two_clicks_before_one_picture_are_both_kept() -> None:
    scene = Scene(snapshot())
    request = request_for(FakeScreen(scene))
    first = taken(request, scene.snapshot)
    for x, y in (FIRST, SECOND, FIRST):
        request.remember_click(scene.snapshot, first, clickmark.for_action(parse_line(f"press #1 {x} {y}")))

    shown = request.for_planner(scene.snapshot, taken(request, scene.snapshot))

    assert shown.has_trail and decoded(shown).height > shown.height


def test_another_document_forgets_the_places_clicked_before() -> None:
    scene = Scene(snapshot())
    request = request_for(FakeScreen(scene))
    click(request, scene, FIRST, painted(RED))
    other = replace(scene.snapshot, binding=Binding("window", (0,), "page", "https://other.example.org/"))
    scene.snapshot = Snapshot(app=APP, window=other.window, binding=other.binding, elements=other.elements)

    shown = click(request, scene, FIRST, painted(BLUE))

    assert not shown.has_trail


def test_a_note_on_its_own_does_not_depend_on_what_is_drawn() -> None:
    assert "note" in INDEPENDENT_VERBS
    assert regions_for(parse_line('note "the sun is at 600 450"'), snapshot()) == ()
