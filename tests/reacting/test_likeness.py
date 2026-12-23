from __future__ import annotations

import numpy
import pytest
from PIL import Image, ImageDraw

from runtime.reacting.likeness import likeness_at
from runtime.reacting.pieces import boxes_of

DARK, WHITE, BLUE, ORANGE = (30, 30, 34), (255, 255, 255), (43, 135, 209), (240, 100, 44)
PAGE = (1700, 1050)
LINE = "what is written under it, in the color of the page or of the thing to click, " * 3


def page(color: tuple[int, int, int], behind: tuple[int, int, int]) -> numpy.ndarray:
    """A thing to click on a panel, and under it a white part of the page that is full of dark text."""
    image = Image.new("RGB", PAGE, WHITE)
    pen = ImageDraw.Draw(image)
    pen.rectangle((0, 0, PAGE[0], 500), fill=behind)
    pen.ellipse((400, 200, 449, 249), fill=color)
    for number in range(25):
        pen.text((20, 520 + 20 * number), LINE, fill=DARK)

    return numpy.asarray(image, dtype=numpy.int16)


@pytest.mark.parametrize(("color", "behind"), [(WHITE, BLUE), (DARK, WHITE)], ids=["as the page", "as the text"])
def test_a_thing_is_found_above_a_page_full_of_text_of_its_color(color: tuple[int, int, int],
                                                                 behind: tuple[int, int, int]) -> None:
    colors = page(color, behind)

    found = likeness_at(colors, (425, 225)).things_in(colors)

    assert [tuple(round(side) for side in blob.center) for blob in found] == [(425, 225)]


def panel(place: tuple[int, int], radius: int) -> numpy.ndarray:
    """A target on a white panel with round corners and a thin edge, on a page of a color that is close to white."""
    image = Image.new("RGB", (662, 434), (236, 243, 251))
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle((20, 80, 640, 380), 12, fill=WHITE, outline=(222, 230, 240))
    pen.ellipse((place[0] - radius, place[1] - radius, place[0] + radius, place[1] + radius), fill=ORANGE)

    return numpy.asarray(image, dtype=numpy.int16)


@pytest.mark.parametrize("radius", [5, 9, 19])
@pytest.mark.parametrize("place", [(45, 105), (55, 186), (330, 105), (330, 354), (615, 230), (330, 230)])
def test_the_edge_of_the_panel_around_a_thing_is_not_taken_for_it(place: tuple[int, int], radius: int) -> None:
    colors = panel(place, radius)

    likeness = likeness_at(colors, place)

    assert likeness is not None and tuple(likeness.color) == ORANGE
    assert [blob.center for blob in likeness.things_in(colors)] == [pytest.approx(place, abs=1.0)]


@pytest.mark.parametrize("share", [0.1, 0.3, 0.45, 0.7])
def test_the_pieces_are_the_ones_that_touch_whatever_their_shape(share: float) -> None:
    chance = numpy.random.default_rng(5)
    for _ in range(20):
        mask = chance.random((23, 31)) < share

        assert sorted(boxes_of(mask, (0, 0), (31, 23))) == sorted(_walked(mask))


def test_only_pieces_of_about_a_size_are_told_however_many_others_there_are() -> None:
    mask = numpy.zeros((200, 200), bool)
    mask[::2, ::2] = True
    mask[49:80, 49:90] = False
    mask[50:79, 50:89] = True

    assert mask.sum() > 9000 and boxes_of(mask, (20, 20), (60, 60)) == [(50, 50, 89, 79)]


def _walked(mask: numpy.ndarray) -> list[tuple[int, int, int, int]]:
    """The box of each piece, from walking over its pixels one by one."""
    left, boxes = {(int(x), int(y)) for y, x in numpy.argwhere(mask)}, []
    while left:
        piece, edge = set(), [left.pop()]
        while edge:
            x, y = edge.pop()
            piece.add((x, y))
            near = {(x + across, y + down) for across in (-1, 0, 1) for down in (-1, 0, 1)} & left
            left -= near
            edge += near
        columns, rows = zip(*piece, strict=True)
        boxes.append((min(columns), min(rows), max(columns) + 1, max(rows) + 1))

    return boxes
