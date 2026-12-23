from __future__ import annotations

import pytest
from PIL import Image

from runtime import look, looksaid, preferences
from runtime.binding import Binding
from runtime.closer import telling
from runtime.fast import config
from tests.vision.test_session_marking import OTHER_BINDING, MarkSession, World, decoded, make_snapshot

WIDE, HIGH = 600, 400


@pytest.fixture(autouse=True)
def clean_looking(monkeypatch: pytest.MonkeyPatch):
    preferences.reset()
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})
    yield
    preferences.reset()


def ran(replies: list[str], world: World | None = None, request: str = "read the small print") -> MarkSession:
    session = MarkSession(world or World(), replies)
    session.handle(request, "en", max_rounds=4)

    return session


def picture_of(turn: dict) -> Image.Image:
    return decoded(turn["picture"])


def test_the_turn_after_a_closer_look_has_the_window_and_the_part_larger_under_it() -> None:
    first, second = ran(["look #1 100 50 300 150", "done"]).planner.turns[:2]

    assert picture_of(first).size == (WIDE, HIGH)
    assert picture_of(second).size == (WIDE, HIGH + 300)          # 200 by 100 points, three times larger
    assert telling.ENLARGED.format(left=100, top=50, right=300, bottom=150, times="3.0") in second["notes"][-1]
    assert f"look   -> {looksaid.ENLARGED}" in second["history"]


def test_the_part_is_sent_once() -> None:
    third = ran(["look #1 100 50 300 150", "look", "done"]).planner.turns[2]

    assert picture_of(third).size == (WIDE, HIGH)
    assert "larger" not in third["notes"][-1]


def test_a_part_is_still_shown_when_the_same_window_went_to_another_page() -> None:
    world = World()
    world.upcoming = [make_snapshot(), make_snapshot(OTHER_BINDING)]

    second = ran(["look #1 100 50 300 150", "done"], world).planner.turns[1]

    assert picture_of(second).size == (WIDE, HIGH + 300)


def test_a_part_of_another_window_is_not_shown() -> None:
    world = World()
    another = Binding("dialog", (0,), "page", "https://board.example.org/")
    world.upcoming = [make_snapshot(), make_snapshot(another)]

    second = ran(["look #1 100 50 300 150", "done"], world).planner.turns[1]

    assert picture_of(second).size == (WIDE, HIGH)
    assert telling.NOT_SHOWN in second["notes"][-1]


def test_a_place_counted_from_the_corner_of_all_that_was_sent_is_the_one_it_shows() -> None:
    session = ran(["look #1 100 50 300 150", "press #1 300 550", "done"])

    assert session.ex.lines == ["press #1 200 100"]


def test_a_place_read_off_the_red_numbers_is_left_as_it_is() -> None:
    session = ran(["look #1 100 50 300 150", "press #1 211 97", "done"])

    assert session.ex.lines == ["press #1 211 97"]


def test_a_part_that_shows_no_more_is_said_and_not_sent() -> None:
    second = ran(["look #1 0 0 600 400", "done"]).planner.turns[1]

    assert picture_of(second).size == (WIDE, HIGH)
    assert telling.NOT_SHOWN in second["notes"][-1]


def test_a_closer_look_takes_no_other_capture() -> None:
    session = ran(["look #1 100 50 300 150", "done"])

    assert session.picture_request.budget.taken == 2


def test_looking_turned_off_shows_no_part(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": False, "always": False, "strict": False})

    turns = ran(["look #1 100 50 300 150", "done"]).planner.turns

    assert all(turn["picture"] is None for turn in turns)
    assert f"look   -> {looksaid.TURNED_OFF}" in turns[1]["history"]


def test_the_picture_before_a_menu_is_kept_without_the_part() -> None:
    session = ran(["look #1 100 50 300 150", "done"])
    sent, _ = session.picture_request.last_sent

    assert isinstance(sent, look.Picture) and sent.closer is None and not sent.closer_note


def test_the_part_is_cut_from_the_checked_capture() -> None:
    world = World()
    world.pixels.image.paste((0, 0, 255), (400, 300, 500, 400))     # 100 50 to 150 100 of the surface

    second = ran(["look #1 100 50 300 150", "done"], world).planner.turns[1]
    under = picture_of(second).crop((0, HIGH, WIDE, HIGH + 300))

    assert under.getpixel((75, 75))[2] > 200 and under.getpixel((75, 75))[0] < 60
