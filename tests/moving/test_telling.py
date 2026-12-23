from __future__ import annotations

import re
from dataclasses import replace

import pytest

from runtime import clicktrail, request
from runtime.actions import LineStream
from runtime.clickmark import PictureGeometry
from runtime.moving import telling, words
from runtime.moving.earlier import CAPTION_HEIGHT, EarlierPictures
from runtime.moving.schema import Mover
from runtime.picturescreen import Captured
from tests.moving.fakes import picture_of, scene, view
from tests.moving.worlds import FRAME, LivePixels, LiveSession, page, quiet

BOX = (45.0, 12.0)


def kept(*moments: float) -> EarlierPictures:
    earlier = EarlierPictures()
    for at in moments:
        image = scene((100 * at, 400, *BOX))
        earlier.keep(Captured(image, FRAME, LivePixels(lambda _: image), 42), view(image, at))

    return earlier


def test_a_picture_of_what_moves_shows_it_as_it_was_half_a_second_and_a_second_before() -> None:
    now = picture_of(scene((500, 400, *BOX)), 5.0)

    earlier = kept(3.6, 3.8, 4.0, 4.2, 4.5, 4.7, 4.9).before(5.0, now.geometry)

    assert [each.age_in_seconds for each in earlier] == [pytest.approx(1.0), pytest.approx(0.5)]
    red, _, _ = earlier[0].image.getpixel((round(400 / 2) + 10, round(400 / 2) + 3))
    assert red > 200


def test_a_picture_of_a_part_of_the_window_goes_with_the_same_part_of_the_earlier_ones() -> None:
    geometry = PictureGeometry((324.0, 268.0, 1000.0, 600.0), tuple(FRAME), 1.0)

    earlier = kept(4.0, 4.5).before(5.0, geometry)

    assert {each.image.size for each in earlier} == {(500, 300)}


def test_pictures_too_old_or_too_new_say_nothing_of_how_it_moves() -> None:
    now = picture_of(scene(), 5.0)

    assert kept(1.0, 4.9).before(5.0, now.geometry) == []


def test_the_large_picture_keeps_its_points_with_the_smaller_ones_under_it() -> None:
    now = picture_of(scene((500, 400, *BOX)), 5.0)

    told = telling.told(now, kept(4.0, 4.5).before(5.0, now.geometry), 5.04)

    assert (told.width, told.height) == (1324, 868)
    assert told.image().size == (1324, 868 + 434 + CAPTION_HEIGHT)
    assert "about 5.0 s after the picture was taken" in told.note() and telling.EARLIER in told.note()


def test_the_way_to_plan_ahead_is_told_only_for_a_picture_of_what_moves() -> None:
    now = picture_of(scene(), 5.0)
    moving = telling.told(now, [], 2.0)

    plain = request.user_message("en", "steer it", page(), [], notes=[now.note()])
    ahead = request.user_message("en", "steer it", page(), [], notes=[moving.note()])
    quoted = request.user_message("en", "steer it", page(), [], notes=[telling.MOVES, now.note()])

    assert telling.STEER in ahead
    assert telling.STEER not in plain and telling.STEER not in quoted


@pytest.mark.parametrize(("measured", "asked"), [("", telling.STEER), (telling.STEPPED, telling.PLAN_AHEAD)])
def test_what_moves_is_steered_until_it_is_seen_to_go_in_steps(measured: str, asked: str) -> None:
    note = telling.told(picture_of(scene(), 5.0), [], 0.8, measured).note()

    assert telling.hint([note]) == asked


def test_what_leaves_the_picture_is_steered_too() -> None:
    mover = Mover(front=(1300.0, 400.0), size=(40.0, 8.0), velocity=(120.0, 0.0), at=5.0)
    note = telling.told(picture_of(scene(), 5.0), [], 2.0, words.of([mover], tuple(FRAME), 5.0, 7.0)).note()

    assert words.THEN_GONE in note and telling.hint([note]) == telling.STEER


@pytest.mark.parametrize(("goes_in_steps", "asked"), [(False, telling.STEER), (True, telling.PLAN_AHEAD)])
def test_only_what_goes_on_evenly_is_steered_from_where_it_was_measured(goes_in_steps: bool, asked: str) -> None:
    mover = Mover(front=(500.0, 400.0), size=(8.0, 40.0), velocity=(0.0, 120.0), at=5.0, goes_in_steps=goes_in_steps)
    measured = words.of([mover], tuple(FRAME), 5.0, 5.8)
    note = telling.told(picture_of(scene(), 5.0), [], 0.8, measured).note()

    message = request.user_message("en", "steer it", page(), [], notes=[note])
    quoted = request.user_message("en", "steer it", page(), [], notes=[note, "an article that ends the notes"])

    assert asked in message
    assert telling.STEER not in quoted and telling.PLAN_AHEAD not in quoted


def test_the_plan_a_reply_begins_with_runs_nothing() -> None:
    stream = LineStream()

    lines = stream.feed("# front at 350 542 going down; to 512 730: right at 350 730\nwait #1 350 730\nkey right\n")

    assert [action.line() for action in lines] == ["wait #1 350 730", "key right"] and not stream.errors


def test_the_click_trail_is_still_told_beside_the_motion() -> None:
    trail = replace(telling.told(picture_of(scene(), 5.0), [], 2.0), has_trail=True)

    assert clicktrail.is_shown([trail.note()]) and telling.is_told([trail.note()])


def test_a_task_on_a_window_that_moves_tells_it_with_the_time_measured_there() -> None:
    session = LiveSession("key down\nwait 0.4\nkey up\nlook", "key left\nlook", "done")

    session.handle("steer it to the exit", "en")

    first, second, _ = [turn["notes"][-1] for turn in session.brain.turns]
    assert telling.MOVES not in first
    assert telling.MOVES in second and telling.EARLIER in second
    assert re.search(r"The first line of a reply runs here about [01]\.\d s", second)


def test_a_quiet_window_is_told_as_ever() -> None:
    session = LiveSession("key down\nlook", "key left\nlook", "done", draw=quiet)

    session.handle("move it to the left", "en")

    assert not any(telling.is_told(turn["notes"]) for turn in session.brain.turns)


def test_the_earlier_pictures_of_a_quiet_window_are_not_kept() -> None:
    session = LiveSession("key down\nlook", "done", draw=quiet)

    session.handle("move it to the left", "en")

    fitted = session.pixels.fitted
    assert fitted and all(max(size) <= 320 for size in fitted)

