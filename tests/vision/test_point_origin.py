from __future__ import annotations

import os

from runtime import pointrules, pointwords, surface
from runtime.actions import parse_line
from runtime.executor import DONE, Executor
from runtime.lang import ROOT
from runtime.look import Picture
from runtime.safety import AllowAll
from tests.support.point_fakes import CANVAS_FRAME, PICTURE_CORNER, Hand, Reader, canvas, screen


def test_the_pictured_element_sets_the_corner_the_points_are_counted_from() -> None:
    snap = screen(canvas(1))

    assert surface.pictured_frame(snap, Picture("x", 1, 600, 400, 1.0)) == CANVAS_FRAME
    assert surface.pictured_frame(snap, None) is None
    assert surface.pictured_frame(snap, Picture("x", 99, 10, 10, 1.0)) is None


def test_a_point_is_grounded_from_the_picture_corner() -> None:
    snap = screen(canvas(1))

    judged = pointrules.judge(parse_line("press #1 300 200"), snap, snap.get(1), None,
                              read=lambda *_: pointwords.Under(words="Draft"), origin=PICTURE_CORNER)

    assert not judged.failure and judged.found[0].point == (310.0, 220.0)


def test_the_hit_is_tested_against_the_lines_own_element_with_two_surfaces() -> None:
    snap = screen(canvas(1, handle="c1"), canvas(2, handle="c2"))

    judged = pointrules.judge(parse_line("drag #1 180 180 400 300"), snap, snap.get(1), Reader("c1"),
                              read=lambda *_: pointwords.Under(), origin=[0.0, 0.0, 800.0, 600.0])

    assert not judged.failure and judged.risk is None


def test_a_point_away_from_the_named_element_is_asked_about() -> None:
    snap = screen(canvas(1, handle="c1"), canvas(2, handle="c2"))

    judged = pointrules.judge(parse_line("press #1 400 300"), snap, snap.get(1), Reader("c2"),
                              read=lambda *_: pointwords.Under(), origin=[0.0, 0.0, 800.0, 600.0])

    assert judged.risk is not None and judged.risk.ask == pointrules.UNSEEN


def test_a_point_outside_the_named_element_is_refused_with_its_place_in_the_picture() -> None:
    snap = screen(canvas(1))

    judged = pointrules.judge(parse_line("press #1 700 300"), snap, snap.get(1), None,
                              read=lambda *_: pointwords.Under(words="Draft"), origin=[0.0, 0.0, 800.0, 600.0])

    assert judged.failure and "600 x 400" in judged.failure and "100 100" in judged.failure


def test_a_point_past_the_picture_edge_is_refused_with_the_elements_place() -> None:
    snap = screen(canvas(1))

    judged = pointrules.judge(parse_line("press #1 900 200"), snap, snap.get(1), None,
                              read=lambda *_: pointwords.Under(), origin=PICTURE_CORNER)

    assert judged.failure and "600 x 400" in judged.failure and "90 80" in judged.failure


def test_a_picture_of_the_element_itself_still_names_its_place_in_the_detail() -> None:
    snap = screen(canvas(1))

    judged = pointrules.judge(parse_line("press #1 900 200"), snap, snap.get(1), None,
                              read=lambda *_: pointwords.Under(), origin=list(CANVAS_FRAME))

    assert judged.failure and "0 0" in judged.failure and "600 x 400" in judged.failure


def test_the_executor_clicks_from_the_picture_corner_when_one_was_shown() -> None:
    hand = Hand()
    executor = Executor(Reader(), AllowAll(), input_device=hand, read_point=lambda *_: pointwords.Under())
    executor.point_origin = PICTURE_CORNER

    result = executor.run(parse_line("press #1 300 200"), screen(canvas(1)), "en")

    assert result.status == DONE and hand.clicks == [(310.0, 220.0, 1, "left")]


def test_without_a_picture_a_point_is_counted_from_the_element() -> None:
    hand = Hand()
    executor = Executor(Reader(), AllowAll(), input_device=hand, read_point=lambda *_: pointwords.Under())

    result = executor.run(parse_line("press #1 300 200"), screen(canvas(1)), "en")

    assert result.status == DONE and hand.clicks == [(400.0, 300.0, 1, "left")]


def test_the_planner_names_the_picture_as_the_corner_of_a_point() -> None:
    with open(os.path.join(ROOT, "data", "prompts", "planner.txt"), encoding="utf-8") as stream:
        line = next(text for text in stream.read().splitlines() if text.startswith("press #N x y "))

    assert "picture" in line and "top-left corner" in line
