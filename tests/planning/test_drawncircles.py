from __future__ import annotations

from base64 import b64encode
from dataclasses import replace
from io import BytesIO

import pytest
from PIL import Image, ImageDraw

from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.look import Picture
from runtime.progress.roundtrip import GOING_ROUND
from runtime.progress.tracker import Progress
from runtime.session_types import Report

SIZE = (800, 600)
CLICK = "press #1 400 500"
SMALL_MARK, LARGE_MARK = (300, 300, 330, 320), (300, 200, 600, 450)
Box = tuple[int, int, int, int]


def window(count: int, clock: str) -> Snapshot:
    surface = Element(1, "AXImage", "canvas", "the whole window", frame=[0.0, 0.0, *map(float, SIZE)], handle="canvas")
    counter = Element(2, "AXButton", "button", f"{count} Arming", frame=[*map(float, (300, 200, 300, 250))], handle="count")

    return Snapshot({"pid": 1}, elements=[surface, counter], texts=[clock] if clock else [])


def drawn(shade: int, box: Box) -> Picture:
    image = Image.new("RGB", SIZE, (128, 128, 128))
    ImageDraw.Draw(image).rectangle(box, fill=(shade, shade, shade))
    encoded = BytesIO()
    image.save(encoded, "PNG")

    return Picture(f"data:image/png;base64,{b64encode(encoded.getvalue()).decode()}", 1, *SIZE, ms=0.0)


def is_told_after(shades: list[int], box: Box, *, clock: bool = False, moves_alone: bool = False) -> bool:
    progress = Progress(Report("en", ""), [], None)
    for turn in range(3):
        progress.observe(window(90 + turn if moves_alone else 0, ""))
    for turn, shade in enumerate(shades):
        if turn:
            progress.applied(parse_line(CLICK), window(turn, ""))
        progress.observe(window(turn if moves_alone else 0, f"1:56:{turn:02} AM" if clock else ""), drawn(shade, box))

    return any(note.startswith(GOING_ROUND.partition("{")[0]) for note in progress.planning())


@pytest.mark.parametrize("box", [SMALL_MARK, (20, 460, 700, 590)])
def test_clicks_that_draw_something_else_each_time_are_progress(box: Box) -> None:
    assert not is_told_after([0, 255, 30, 220, 60], box)


def test_a_click_that_draws_a_small_mark_after_a_circle_ends_it() -> None:
    progress = Progress(Report("en", ""), [], None)
    tabs = [replace(window(0, ""), texts=[name]) for name in ("Shapes", "Colors")]
    still, marked = drawn(128, SMALL_MARK), drawn(255, SMALL_MARK)
    progress.observe(tabs[0], still)
    for turn in range(1, 8):
        progress.applied(parse_line(f"press #1 {100 + turn % 2} 50"), tabs[turn % 2])
        progress.observe(replace(tabs[turn % 2], window=f"Editor {turn}"), still)
    assert progress.trips.is_going_round

    progress.applied(parse_line(CLICK), tabs[1])
    progress.observe(tabs[1], marked)

    assert not progress.trips.is_going_round


def test_the_pixels_of_a_count_that_moves_by_itself_do_not_make_a_screen_new() -> None:
    assert is_told_after([0, 255, 30, 220, 60], LARGE_MARK, moves_alone=True)
    assert not is_told_after([0, 255, 30, 220, 60], (20, 460, 700, 590), moves_alone=True)


def test_a_small_mark_that_changes_beside_a_clock_may_be_the_clock() -> None:
    assert is_told_after([0, 255, 30, 220, 60], SMALL_MARK, clock=True)


def test_clicks_of_one_reply_that_no_read_followed_are_no_circle() -> None:
    progress = Progress(Report("en", ""), [], None)
    shown = window(0, "1:56:00 AM")
    progress.observe(shown, drawn(128, SMALL_MARK))
    for _ in range(4):
        progress.applied(parse_line(CLICK), shown)
    progress.observe(shown, drawn(128, SMALL_MARK))

    assert not progress.trips.is_going_round


def test_a_focus_that_moves_by_itself_does_not_hide_that_a_click_draws_something() -> None:
    progress = Progress(Report("en", ""), [], None)
    for turn in range(3):
        shown = window(0, "")
        shown.elements[1].focused = bool(turn % 2)
        progress.observe(shown)
    for shade in (0, 255, 30, 220, 60):
        progress.observe(window(0, ""), drawn(shade, SMALL_MARK))
        progress.applied(parse_line(CLICK), window(0, ""))
    progress.observe(window(0, ""), drawn(255, SMALL_MARK))

    assert not progress.trips.is_going_round
