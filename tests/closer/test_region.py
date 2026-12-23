from __future__ import annotations

import pytest

from runtime.actions import ParseError, parse_line
from runtime.clickmark import geometry_of
from runtime.closer.region import asked_by, within
from runtime.pictureencoding import Picture
from runtime.snapshot import Element, Snapshot

WINDOW = [40.0, 30.0, 800.0, 600.0]
SURFACE = [100.0, 100.0, 600.0, 400.0]
ICON = Element(2, "AXButton", "button", "", frame=[300.0, 200.0, 16.0, 16.0])
SNAPSHOT = Snapshot(app={}, elements=[Element(1, "AXImage", "canvas", "", frame=SURFACE), ICON])
PICTURE = Picture("", 1, 600, 400, 0.0, geometry=geometry_of(SURFACE, WINDOW, 2.0))


@pytest.mark.parametrize("line", ["look", "look #1", "look #1 20 30", "look #1 20 30 120 90"])
def test_a_look_is_written_back_as_it_was_read(line: str) -> None:
    assert parse_line(line).line() == line


@pytest.mark.parametrize("line", ["look 20 30 120 90", "look #1 20", "look #1 20 30 120", 'look "the icon"',
                                  "look closer"])
def test_a_look_that_names_no_whole_part_is_refused(line: str) -> None:
    with pytest.raises(ParseError):
        parse_line(line)


def test_two_corners_are_counted_from_the_corner_of_the_picture() -> None:
    assert asked_by(parse_line("look #1 20 30 220 130"), SNAPSHOT, PICTURE) == (120.0, 130.0, 200, 100)


def test_the_corners_may_come_in_any_order() -> None:
    swapped = asked_by(parse_line("look #1 220 130 20 30"), SNAPSHOT, PICTURE)

    assert swapped == asked_by(parse_line("look #1 20 30 220 130"), SNAPSHOT, PICTURE)


def test_the_points_of_a_part_count_from_the_picture_whatever_element_is_named() -> None:
    of_a_control = asked_by(parse_line("look #2 20 30 220 130"), SNAPSHOT, PICTURE)

    assert of_a_control == asked_by(parse_line("look #1 20 30 220 130"), SNAPSHOT, PICTURE)


def test_a_point_asks_for_what_is_around_it() -> None:
    left, top, width, height = asked_by(parse_line("look #1 300 200"), SNAPSHOT, PICTURE)

    assert (left + width / 2, top + height / 2) == (400.0, 300.0)


def test_a_small_control_is_seen_with_what_is_next_to_it() -> None:
    left, top, width, height = asked_by(parse_line("look #2"), SNAPSHOT, PICTURE)

    assert width > 16 and height > 16
    assert (left + width / 2, top + height / 2) == (308.0, 208.0)


@pytest.mark.parametrize("line", ["look", "look #9"])
def test_a_look_at_nothing_that_is_there_names_no_part(line: str) -> None:
    assert asked_by(parse_line(line), SNAPSHOT, PICTURE) is None


def test_a_part_is_cut_to_what_the_picture_shows() -> None:
    assert within((50.0, 90.0, 100.0, 60.0), tuple(SURFACE)) == (0, 0, 50, 50)
    assert within((0.0, 0.0, 50.0, 50.0), tuple(SURFACE)) is None
