from __future__ import annotations

from runtime import surface
from runtime.actions import Action, parse_line
from runtime.axtree import Element
from runtime.look import Picture
from runtime.pointfresh import PointLine, revive_point_line
from runtime.snapshot import Snapshot
from tests.support.vision_capture import BOARD, PictureReader, WindowPixels, picture_request

PICTURE_CORNER = [10.0, 20.0, 800.0, 600.0]
CANVAS_FRAME = [100.0, 100.0, 600.0, 400.0]
BOARD_FRAME = [10.0, 10.0, 30.0, 30.0]


class Reader:
    def __init__(self, handle: str | None = None) -> None:
        self.ax = self
        self.handle = handle

    def front(self) -> dict:
        return {"name": "App", "bundle_id": "app", "pid": 7}

    def element_at(self, pid: int, x: float, y: float) -> str | None:
        return self.handle


class Hand:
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


def bound(*elements: Element) -> Snapshot:
    return Snapshot(app={"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 7}, window="Board",
                    binding=BOARD, elements=list(elements))


def board() -> Snapshot:
    return bound(canvas(1, handle="c1"), canvas(2, handle="c2"))


def pictured(snapshot: Snapshot, pixels: WindowPixels) -> Picture:
    request = picture_request(PictureReader(snapshot), pixels, lambda: True)
    picture = request.take(snapshot)
    assert picture is not None

    return picture


def kept_after(planned: Snapshot, fresh: Snapshot, pixels: WindowPixels, line: str) -> Action | None:
    picture = pictured(planned, pixels)
    request = picture_request(PictureReader(fresh), pixels, lambda: True)

    return revive_point_line(PointLine(parse_line(line), planned, fresh, picture, request))
