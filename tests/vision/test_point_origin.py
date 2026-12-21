"""A point of a point line is counted from the picture the planner was shown. Fakes only."""
from __future__ import annotations

import os

from runtime import pointrules, pointwords, surface
from runtime.actions import Action, parse_line
from runtime.axtree import Element
from runtime.executor import DONE, Executor
from runtime.lang import ROOT
from runtime.look import Picture
from runtime.pointfresh import PointLine, revive_point_line
from runtime.safety import AllowAll
from runtime.snapshot import Snapshot
from tests.support.vision_capture import BOARD, PictureReader, WindowPixels, picture_request
from tests.vision.test_look import pixels_for

PICTURE_CORNER = [10.0, 20.0, 800.0, 600.0]
CANVAS_FRAME = [100.0, 100.0, 600.0, 400.0]


class Reader:
    """The live accessibility handle at any point, for the hit test."""

    def __init__(self, handle: str | None = None) -> None:
        self.ax = self
        self.handle = handle

    def front(self) -> dict:
        return {"name": "App", "bundle_id": "app", "pid": 7}

    def element_at(self, pid: int, x: float, y: float) -> str | None:
        return self.handle


class Hand:
    """Records the pointer instead of touching it."""

    def __init__(self) -> None:
        self.clicks: list = []
        self.drags: list = []

    def click(self, x, y, count=1, should_stop=None, button="left", settle_s=0.04) -> bool:
        self.clicks.append((x, y, count, button))

        return True

    def drag(self, x1, y1, x2, y2, should_stop=None) -> bool:
        self.drags.append((x1, y1, x2, y2))

        return True

    def glide_to(self, x, y, ms=180, should_stop=None) -> bool:
        return True

    def pointer_position(self) -> tuple[float, float]:
        return 0.0, 0.0


def canvas(identifier: int = 1, handle: str | None = None, seen: bool = True) -> Element:
    return Element(identifier, "AXImage", "canvas", surface.surface_label(CANVAS_FRAME),
                   frame=list(CANVAS_FRAME), handle=handle, in_web=True, seen=seen)


def screen(*elements: Element) -> Snapshot:
    return Snapshot(app={"name": "App", "bundle_id": "app", "pid": 7}, elements=list(elements))


def board() -> Snapshot:
    return Snapshot(app={"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 7}, window="Board",
                    binding=BOARD, elements=[canvas(1, handle="c1"), canvas(2, handle="c2")])


def pictured(snapshot: Snapshot, pixels: WindowPixels) -> Picture:
    request = picture_request(PictureReader(snapshot), pixels, lambda: True)
    picture = request.take(snapshot)
    assert picture is not None

    return picture


def kept_after(planned: Snapshot, fresh: Snapshot, pixels: WindowPixels, line: str) -> Action | None:
    picture = pictured(planned, pixels)
    request = picture_request(PictureReader(fresh), pixels, lambda: True)

    return revive_point_line(PointLine(parse_line(line), planned, fresh, picture, request))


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

    judged = pointrules.judge(parse_line("drag #1 80 80 400 300"), snap, snap.get(1), Reader("c1"),
                              read=lambda *_: pointwords.Under(), origin=[0.0, 0.0, 800.0, 600.0])

    assert not judged.failure and judged.risk is None


def test_a_point_away_from_the_named_element_is_asked_about() -> None:
    snap = screen(canvas(1, handle="c1"), canvas(2, handle="c2"))

    judged = pointrules.judge(parse_line("press #1 400 300"), snap, snap.get(1), Reader("c2"),
                              read=lambda *_: pointwords.Under(), origin=[0.0, 0.0, 800.0, 600.0])

    assert judged.risk is not None and judged.risk.ask == pointrules.UNSEEN


def test_a_point_outside_the_picture_is_refused_with_its_size() -> None:
    snap = screen(canvas(1))

    judged = pointrules.judge(parse_line("press #1 900 200"), snap, snap.get(1), None,
                              read=lambda *_: pointwords.Under(), origin=[10.0, 20.0, 800.0, 600.0])

    assert judged.failure and "800 x 600" in judged.failure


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


def test_a_point_line_on_a_surface_survives_a_whole_window_picture() -> None:
    planned, fresh = board(), board()
    pixels = pixels_for(planned)
    picture = pictured(planned, pixels)
    assert picture.element_id == 3 and planned.get(3).role == "AXWindow"

    kept = kept_after(planned, fresh, pixels, "drag #1 300 200 320 220")

    assert kept is not None and kept.target == 1


def test_a_point_line_on_a_surface_is_stale_when_its_pictured_region_changed() -> None:
    planned = board()
    pixels = pixels_for(planned)
    picture = pictured(planned, pixels)
    pixels.image.paste("black", (600, 400, 720, 480))
    request = picture_request(PictureReader(board()), pixels, lambda: True)

    kept = revive_point_line(PointLine(parse_line("drag #1 300 200 320 220"), planned, board(), picture, request))

    assert kept is None


def test_the_planner_names_the_picture_as_the_corner_of_a_point() -> None:
    with open(os.path.join(ROOT, "data", "prompts", "planner.txt"), encoding="utf-8") as stream:
        line = next(text for text in stream.read().splitlines() if text.startswith("press #N x y "))

    assert "picture" in line and "top-left corner" in line
