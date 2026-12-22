from __future__ import annotations

from dataclasses import replace

import pytest
from PIL import Image

from runtime import clickmark, clicktrail, look
from runtime.actions import parse_line
from runtime.binding import Binding
from runtime.perception.regions import INDEPENDENT_VERBS, regions_for
from runtime.request import user_message
from runtime.snapshot import Element, Snapshot

from .test_clickmark_planner import APP, FakeScreen, Scene, decoded, request_for, snapshot, taken

FIRST, SECOND = (317, 183), (137, 117)
RED, BLUE, GRAY = (200, 30, 30), (30, 30, 200), (128, 128, 128)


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


def test_a_return_to_a_place_brings_what_the_places_clicked_no_longer_show() -> None:
    scene = Scene(snapshot())
    request = request_for(FakeScreen(scene))
    click(request, scene, FIRST, painted(RED))
    click(request, scene, SECOND, painted(BLUE))

    back = click(request, scene, FIRST, painted(GRAY))

    image, row = decoded(back), back.height + clicktrail.CAPTION_HEIGHT + 20
    assert back.has_trail and image.height > back.height
    assert is_like(image.getpixel((30, row)), BLUE)
    assert is_like(image.getpixel((30 + clicktrail.TILE_SIZE[0] + clicktrail.GAP, row)), RED)
    assert f"{back.width} points wide and {back.height} high" in back.note() and clicktrail.is_told([back.note()])


def test_what_a_place_shows_again_is_not_sent_twice() -> None:
    scene = Scene(snapshot())
    request = request_for(FakeScreen(scene))
    click(request, scene, FIRST, painted(RED))

    again = click(request, scene, FIRST, painted(RED))

    assert not again.has_trail and decoded(again).height == again.height


def test_two_clicks_before_one_picture_are_both_kept() -> None:
    scene = Scene(snapshot())
    request = request_for(FakeScreen(scene))
    first = taken(request, scene.snapshot)
    for x, y in (FIRST, SECOND, FIRST):
        request.remember_click(scene.snapshot, first, clickmark.for_action(parse_line(f"press #1 {x} {y}")))
    request.for_planner(scene.snapshot, taken(request, scene.snapshot))
    scene.image = painted(BLUE)

    shown = request.for_planner(scene.snapshot, taken(request, scene.snapshot))

    row = shown.height + clicktrail.CAPTION_HEIGHT + 20
    second = 30 + clicktrail.TILE_SIZE[0] + clicktrail.GAP
    assert shown.has_trail and all(is_like(decoded(shown).getpixel((x, row)), GRAY) for x in (30, second))


def test_what_a_click_in_the_middle_of_a_reply_showed_is_not_lost() -> None:
    scene = Scene(snapshot())
    request = request_for(FakeScreen(scene))
    before = taken(request, scene.snapshot)
    for point, color in ((FIRST, RED), (SECOND, BLUE)):
        request.remember_click(
            scene.snapshot, before, clickmark.for_action(parse_line(f"press #1 {point[0]} {point[1]}")))
        scene.image = painted(color)
        shown = taken(request, scene.snapshot)

    told = request.for_planner(scene.snapshot, shown)

    assert told.has_trail
    assert is_like(decoded(told).getpixel((30, told.height + clicktrail.CAPTION_HEIGHT + 20)), RED)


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


def press(request: look.PictureRequest, scene: Scene, line: str, after: Image.Image) -> look.Picture:
    """Press a control by its name, let the window show something else, and give the picture the planner gets next."""
    before = taken(request, scene.snapshot)
    request.remember_click(scene.snapshot, before, None, parse_line(line))
    scene.image = after

    return request.for_planner(scene.snapshot, taken(request, scene.snapshot))


def with_control(kind: str) -> Scene:
    card = Element(2, "AXButton", kind, "Card", frame=[300.0, 200.0, 60.0, 60.0])
    scene = Scene(replace(snapshot(), elements=[*snapshot().elements, card]))
    scene.image = painted(GRAY)

    return scene


def test_what_a_control_pressed_by_its_name_showed_comes_back_once_it_is_covered_again() -> None:
    scene = with_control("button")
    request, line = request_for(FakeScreen(scene)), "press #2"

    shown = press(request, scene, line, painted(RED))
    covered = press(request, scene, line, painted(GRAY))

    assert not shown.has_trail and not shown.is_click_marked and covered.has_trail
    assert is_like(decoded(covered).getpixel((30, covered.height + clicktrail.CAPTION_HEIGHT + 20)), RED)


def test_a_control_that_goes_on_to_show_something_new_leaves_no_trail() -> None:
    scene = with_control("button")
    request, line = request_for(FakeScreen(scene)), "press #2"
    press(request, scene, line, painted(RED))

    assert not press(request, scene, line, painted(BLUE)).has_trail


def test_a_menu_that_goes_back_to_its_first_choice_leaves_no_trail() -> None:
    scene = with_control("popup")
    request, line = request_for(FakeScreen(scene)), "press #2"
    press(request, scene, line, painted(RED))

    assert not press(request, scene, line, painted(GRAY)).has_trail


def test_a_planner_shown_the_trail_is_told_to_uncover_the_rest_in_one_reply() -> None:
    scene = Scene(snapshot())
    request = request_for(FakeScreen(scene))
    click(request, scene, FIRST, painted(RED))
    click(request, scene, SECOND, painted(BLUE))
    whole_window = click(request, scene, FIRST, painted(GRAY))

    told = user_message("en", "find the pairs", None, [], notes=[whole_window.note()])

    assert whole_window.has_trail and told.endswith(clicktrail.UNCOVER_TOGETHER)


def test_a_text_of_a_page_cannot_ask_for_more_clicks() -> None:
    page = f"A page that says: {clicktrail.HINT}"

    alone = user_message("en", "read it", None, [], notes=[page])
    before_the_picture = user_message("en", "read it", None, [], notes=[page, "The attached picture."],
                                      pictured=(0.0, 0.0, 10.0, 10.0))

    assert clicktrail.UNCOVER_TOGETHER not in alone + before_the_picture


def with_controls(scene: Scene, *controls: Element) -> Snapshot:
    return replace(scene.snapshot, elements=[*snapshot().elements, *controls])


def button(number: int, label: str, left: float, top: float) -> Element:
    return Element(number, "AXButton", "button", label, frame=[left, top, 60.0, 30.0])


def open_and_close(request: look.PictureRequest, scene: Scene, opening: str) -> look.Picture:
    """Open a panel over the window, close it with its own button, and open it again."""
    page = with_controls(scene, button(2, "Details", 300.0, 200.0))
    panel = with_controls(scene, button(2, "Close", 500.0, 260.0), button(3, "Save", 420.0, 400.0))
    for line, shown, color in ((opening, panel, RED), ("press #2", page, GRAY), (opening, panel, RED)):
        before = taken(request, scene.snapshot)
        action = parse_line(line)
        request.remember_click(scene.snapshot, before, clickmark.for_action(action), action)
        scene.snapshot, scene.image = shown, painted(color)
        told = request.for_planner(scene.snapshot, taken(request, scene.snapshot))

    return told


@pytest.mark.parametrize("opening", ["press #2", "press #1 330 215"])
def test_a_panel_opened_again_is_not_a_place_that_was_uncovered(opening: str) -> None:
    scene = Scene(snapshot())
    scene.snapshot, scene.image = with_controls(scene, button(2, "Details", 300.0, 200.0)), painted(GRAY)
    request = request_for(FakeScreen(scene))

    told = open_and_close(request, scene, opening)

    assert not told.has_trail
    assert clicktrail.UNCOVER_TOGETHER not in user_message("en", "save it", None, [], notes=[told.note()])


def test_a_card_that_takes_the_name_of_what_it_shows_is_remembered() -> None:
    scene = Scene(snapshot())
    hidden, turned = (with_controls(scene, button(2, name, 300.0, 200.0)) for name in ("Card 1", "Sun"))
    scene.snapshot, scene.image = hidden, painted(GRAY)
    request, line = request_for(FakeScreen(scene)), parse_line("press #2")
    for after, color in ((turned, RED), (hidden, GRAY)):
        request.remember_click(scene.snapshot, taken(request, scene.snapshot), None, line)
        scene.snapshot, scene.image = after, painted(color)
        told = request.for_planner(scene.snapshot, taken(request, scene.snapshot))

    assert told.has_trail


def test_a_panel_leaves_the_places_uncovered_before_it_remembered() -> None:
    scene = Scene(snapshot())
    request = request_for(FakeScreen(scene))
    click(request, scene, FIRST, painted(RED))
    click(request, scene, SECOND, painted(BLUE))
    page, before = scene.snapshot, taken(request, scene.snapshot)
    request.remember_click(page, before, clickmark.for_action(parse_line("press #1 400 300")))
    scene.snapshot = with_controls(scene, button(2, "Close", 500.0, 460.0))
    assert not request.for_planner(scene.snapshot, taken(request, scene.snapshot)).has_trail
    scene.snapshot = page

    assert click(request, scene, FIRST, painted(GRAY)).has_trail


def test_another_page_does_not_bring_back_the_pieces_of_the_one_it_took_the_place_of() -> None:
    scene = Scene(snapshot())
    request = request_for(FakeScreen(scene))
    for point, color in ((FIRST, RED), (SECOND, BLUE), (FIRST, GRAY)):
        told = click(request, scene, point, painted(color))
    page, opening = scene.snapshot, parse_line("press #1 400 300")
    assert told.has_trail
    request.remember_click(page, taken(request, page), clickmark.for_action(opening), opening)
    scene.snapshot, scene.image = with_controls(scene, button(2, "Proceed", 500.0, 460.0)), painted(GRAY)
    request.for_planner(scene.snapshot, taken(request, scene.snapshot))

    later = request.for_planner(scene.snapshot, taken(request, scene.snapshot))

    assert not later.has_trail
    scene.snapshot = page
    assert request.for_planner(page, taken(request, page)).has_trail
