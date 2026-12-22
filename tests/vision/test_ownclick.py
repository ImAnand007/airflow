from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

import pytest

from runtime import surface
from runtime.actions import Action, parse_line
from runtime.pointfresh import PointLine, follow_own_step
from runtime.pointwords import Under
from runtime.result import DONE, Result
from runtime.snapshot import Element, Snapshot
from tests.support.vision_capture import BOARD, PictureReader, WindowPixels, picture_request
from tests.vision.test_look import WINDOW, Hands, Planner, pixels_for, whiteboard
from tests.vision.test_visual_dispatch import LocalSession

APP = {"name": "Browser", "bundle_id": "org.example.browser", "pid": 7}
CANVAS, PAGE = "press #1 {} {}", "press #2 {} {}"
CLICKS = ((100, 100), (300, 200))
HOME = Element(1, "AXLink", "link", "Home", frame=[10.0, 10.0, 90.0, 20.0], handle="home", in_web=True)
SQUARE = Element(2, "AXButton", "button", "e4", frame=[280.0, 180.0, 40.0, 40.0], handle="square", in_web=True)


def page(*elements: Element) -> Snapshot:
    """A page whose board has no name: the picture is of the whole window."""
    return Snapshot(app=APP, window="Board", binding=BOARD, elements=[HOME, *elements])


class PointReader(PictureReader):
    hit: object = None
    roles: dict[object, dict[str, object]] = {"square drawn": {"AXRole": "AXGroup", "AXParent": BOARD.page},
                                              "button": {"AXRole": "AXButton", "AXParent": BOARD.page},
                                              "notice": {"AXRole": "AXStaticText", "AXValue": "Your turn",
                                                         "AXParent": BOARD.page}}

    def element_at(self, pid: int, x: float, y: float) -> object:
        """What the live page answers at any point."""
        return self.hit

    def attrs(self, handle: object, names: Sequence[str]) -> dict[str, object]:
        """What the live page says of the drawn content, and of the listed controls."""
        return self.roles.get(handle) or super().attrs(handle, names)


class LightingHands(Hands):
    """Light up the place of the second click when the first line runs."""

    words = ""
    appears: Element | None = None

    def __init__(self, pixels: WindowPixels, reader: PointReader, corner: float) -> None:
        super().__init__(pixels)
        self.reader, self.corner = reader, corner

    def read_point(self, reader: object, pid: int | None, x: float, y: float) -> Under:
        return Under(words=self.words)

    def run(self, action: Action, snapshot: Snapshot, lang: str) -> Result:
        if not self.ran:
            left, top = (round(2 * (self.corner + place)) for place in CLICKS[1])
            self.pixels.image.paste("yellow", (left - 40, top - 40, left + 40, top + 40))
            if self.appears is not None:
                self.reader.snapshot = page(self.appears)

        self.ran.append(action.line())
        return Result(DONE, action.line())


def played(window: Snapshot, line: str, *, first: str = "", second: str = "", hit: object = "c",
           **hands: object) -> list[str]:
    """What one reply with two lines runs when the first line lights up the place of the second."""
    reader, pixels = PointReader(window), pixels_for(window)
    reader.hit = hit
    executor = LightingHands(pixels, reader, window.elements[0].frame[0] if "#1" in line else WINDOW[0])
    for name, chosen in hands.items():
        setattr(executor, name, chosen)
    clicks = [first or line.format(*CLICKS[0]), second or line.format(*CLICKS[1])]
    session = LocalSession(Planner(["\n".join(clicks), "done"]), executor, reader, log=lambda *_: None,
                           watch_factory=lambda: None, settle_s=0)
    session.picture_request = picture_request(reader, pixels, lambda: True)
    session.handle("move the piece", "en")

    return executor.ran


BOTH = [[line.format(*click) for click in CLICKS] for line in (CANVAS, PAGE)]


def test_a_click_runs_on_the_point_of_a_canvas_the_click_before_it_lit_up() -> None:
    assert played(whiteboard(), CANVAS) == BOTH[0]


@pytest.mark.parametrize("hit", ["square drawn", BOARD.page])
def test_a_click_runs_on_the_bare_point_of_a_page_the_click_before_it_lit_up(hit: object) -> None:
    assert played(page(), PAGE, hit=hit) == BOTH[1]


@pytest.mark.parametrize(("window", "line"), [(whiteboard(), CANVAS), (page(), PAGE)])
def test_a_menu_opens_on_the_point_the_click_before_it_lit_up(window: Snapshot, line: str) -> None:
    clicked, menu = line.format(*CLICKS[0]), line.replace("press", "menu")

    assert played(window, menu, first=clicked, hit=window.elements[0].handle if line == CANVAS else BOARD.page) == [
        clicked, menu.format(*CLICKS[1])]


@pytest.mark.parametrize("change", [{"hit": "button"}, {"words": "Delete account"}])
def test_a_point_of_a_canvas_with_a_risk_or_something_over_it_is_stale(change: dict) -> None:
    assert played(whiteboard(), CANVAS, **change) == BOTH[0][:1]


@pytest.mark.parametrize("change", [
    {"hit": "button"}, {"hit": "notice"}, {"hit": None}, {"hit": "square drawn", "words": "Delete account"},
    {"hit": "square", "appears": SQUARE},
])
def test_a_point_of_a_page_that_is_no_longer_bare_is_stale(change: dict) -> None:
    assert played(page(), PAGE, **change) == BOTH[1][:1]


@pytest.mark.parametrize("first", ["press #1 300 200", 'type "Title"', "key escape", "key enter"])
@pytest.mark.parametrize("second", ["press #1 300 200", "menu #1 300 200", "drag #1 300 200 100 100"])
def test_a_line_runs_on_the_point_that_the_step_before_it_in_the_reply_drew_again(
        first: str, second: str, monkeypatch: pytest.MonkeyPatch) -> None:
    assert played(whiteboard(), CANVAS, first=first, second=second) == [first, second]
    assert played(whiteboard(), CANVAS, first=first, second=second, hit="button") == [first]

    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    is_click_after_click = first.startswith("press") and second.startswith("press")
    assert played(whiteboard(), CANVAS, first=first, second=second) == [first, second][:1 + is_click_after_click]


@pytest.mark.parametrize("first", ["key pagedown", "key cmd+down", "scroll down", "drag #1 300 200 100 100"])
def test_a_point_is_stale_after_a_step_that_may_have_moved_what_is_at_it(first: str) -> None:
    assert played(whiteboard(), CANVAS, first=first) == [first]


def planned_line(planned: Snapshot, fresh: Snapshot) -> PointLine:
    pixels = pixels_for(planned)
    picture = picture_request(PictureReader(planned), pixels, lambda: True).take(planned)
    assert picture is not None
    fresh.add([replace(planned.get(picture.element_id), id=len(fresh.elements) + 1)])

    return PointLine(parse_line(f"press #{picture.element_id} 300 200"), planned, fresh, picture, None)


CLICK = parse_line("press #1 100 100")


def test_a_kept_click_takes_the_number_the_window_has_now() -> None:
    planned = page(SQUARE)
    fresh = page(SQUARE, replace(SQUARE, id=3, handle="new", frame=[500.0, 10.0, 20.0, 20.0]))

    kept = follow_own_step(planned_line(planned, fresh), CLICK)

    assert kept is not None and kept.line() == "press #4 300 200"


@pytest.mark.parametrize("changes", [
    {"elements": [HOME, replace(SQUARE, label="Resign")]}, {"elements": [HOME, replace(SQUARE, selected=True)]},
    {"elements": [HOME]}, {"dialog": "sheet"}, {"binding": replace(BOARD, url="https://other.example.org/")},
])
def test_a_click_is_stale_when_its_control_or_its_page_is_another(changes: dict) -> None:
    assert follow_own_step(planned_line(page(SQUARE), replace(page(SQUARE), **changes)), CLICK) is None


def test_a_click_outside_a_page_never_follows_another() -> None:
    planned = replace(whiteboard(), binding=replace(BOARD, page=None))

    assert planned.elements[0].kind == surface.SURFACE_KIND
    assert follow_own_step(replace(planned_line(page(SQUARE), page(SQUARE)), planned=planned, fresh=planned),
                            CLICK) is None
