import sys
import types
from collections.abc import Callable
from dataclasses import dataclass

import pytest

from runtime import pointwords

FRAME = [0.0, 0.0, 200.0, 100.0]
POINT = (100.0, 50.0)
Box = tuple[str, list[float]]
Reader = Callable[..., list[Box]]


@dataclass(frozen=True)
class FakeBitmap:
    width: int
    height: int


@dataclass(frozen=True)
class FakeCrop:
    region: tuple[float, float, float, float]


class FakeQuartz(types.ModuleType):
    def __init__(self) -> None:
        super().__init__("Quartz")
        self.regions: list[tuple[float, float, float, float]] = []

    def CGImageGetWidth(self, image: FakeBitmap) -> int:
        return image.width

    def CGRectMake(self, x: float, y: float, width: float, height: float) -> tuple[float, float, float, float]:
        return (x, y, width, height)

    def CGImageCreateWithImageInRect(self, image: FakeBitmap,
                                     region: tuple[float, float, float, float]) -> FakeCrop:
        self.regions.append(region)
        return FakeCrop(region)


@pytest.fixture(autouse=True)
def fake_quartz(monkeypatch: pytest.MonkeyPatch) -> FakeQuartz:
    fake = FakeQuartz()
    monkeypatch.setitem(sys.modules, "Quartz", fake)
    return fake


def _window() -> tuple[FakeBitmap, list[float]]:
    return FakeBitmap(200, 100), FRAME


def _reader(boxes: list[Box]) -> Reader:
    def read(image: object, languages: list[str] | None = None, level: str | None = None) -> list[Box]:
        return list(boxes)
    return read


def test_a_word_under_the_point_is_returned():
    window = _window()

    read = _reader([("Send", [0.5, 0.5, 0.2, 0.1])])

    assert pointwords.words_at(0, POINT[0], POINT[1], window=window, read=read) == "Send"


def test_a_word_forty_points_away_is_not_returned():
    window = _window()

    read = _reader([("Delete", [0.7, 0.5, 0.2, 0.1])])

    assert pointwords.words_at(0, POINT[0], POINT[1], window=window, read=read) == ""


def test_every_text_at_the_point_is_given_so_a_short_word_beside_a_long_line_is_still_judged():
    window = _window()

    read = _reader([("Send", [0.5, 0.5, 0.05, 0.1]), ("Thanks, see you tomorrow", [0.5, 0.5, 0.3, 0.1])])

    assert pointwords.words_at(0, POINT[0], POINT[1], window=window, read=read) == "Send | Thanks, see you tomorrow"


def test_what_is_under_a_point_tells_apart_a_screen_it_cannot_read_a_point_outside_and_an_icon_with_a_name():
    window = _window()
    nothing = _reader([])
    grab = lambda pid: window

    assert pointwords.under(None, 7, POINT[0], POINT[1], grab=grab, read=nothing,
                            allowed=lambda: False).readable is False
    assert pointwords.under(None, 7, POINT[0], POINT[1], grab=lambda pid: (None, None), read=nothing,
                            allowed=lambda: True).readable is False
    assert pointwords.under(None, 7, FRAME[0] - 30, POINT[1], grab=grab, read=nothing,
                            allowed=lambda: True).inside is False
    named = pointwords.under(None, 7, POINT[0], POINT[1], grab=grab, read=nothing, allowed=lambda: True,
                             name=lambda *a: "Send now")
    assert (named.readable, named.inside, named.words) == (True, True, "Send now")


def test_a_point_at_the_window_edge_clamps_the_region():
    window = _window()

    read = _reader([("Home", [0.0, 0.5, 0.1, 0.1])])

    assert pointwords.words_at(0, 1.0, POINT[1], window=window, read=read) == "Home"


def test_a_window_already_taken_is_not_captured_again():
    window = _window()
    captured = []

    def grab(pid: int) -> tuple[FakeBitmap, list[float]]:
        captured.append(pid)
        return window

    read = _reader([("Send", [0.5, 0.5, 0.2, 0.1])])

    assert pointwords.words_at(0, POINT[0], POINT[1], grab=grab, read=read) == "Send"
    assert captured == [0]

    assert pointwords.words_at(0, POINT[0], POINT[1], grab=grab, read=read, window=window) == "Send"
    assert captured == [0]


def test_nothing_is_read_when_the_window_cannot_be_captured():
    assert pointwords.words_at(0, POINT[0], POINT[1], grab=lambda pid: (None, None), read=_reader([])) == ""


def test_nothing_is_read_when_there_is_no_text():
    window = _window()

    assert pointwords.words_at(0, POINT[0], POINT[1], window=window, read=_reader([])) == ""


def test_a_word_under_the_point_is_read_from_the_region_around_it_at_screen_scale(fake_quartz: FakeQuartz):
    image = FakeBitmap(800, 400)
    frame = [0.0, 0.0, 400.0, 200.0]
    read = _reader([("Enviar", [0.5, 0.5, 0.2, 0.1])])

    assert pointwords.words_at(0, 200.0, 100.0, window=(image, frame), read=read) == "Enviar"
    assert fake_quartz.regions == [(160.0, 116.0, 480.0, 168.0)]


class NamedText:
    """A reader whose hit test answers with one text element and the attributes it carries."""

    def __init__(self, attributes: dict) -> None:
        self.ax = self
        self.attributes = attributes

    def element_at(self, pid: int, x: float, y: float) -> str:
        return "text"

    def attrs(self, handle: object, names: list[str]) -> dict:
        return {name: self.attributes.get(name) for name in names}


def test_a_text_element_is_named_by_the_value_it_holds():
    assert pointwords.name_from({"AXRole": "AXStaticText", "AXValue": "Delete"}) == "Delete"
    assert pointwords.name_from({"AXRole": "AXStaticText", "AXTitle": "Send", "AXValue": "Delete"}) == "Send | Delete"


def test_a_value_that_is_not_a_text_element_names_nothing():
    assert pointwords.name_from({"AXRole": "AXGroup", "AXValue": "Delete"}) == ""
    assert pointwords.name_from({"AXRole": "AXImage", "AXValue": "a photo"}) == ""


def test_the_name_at_a_point_reads_the_value_of_a_text_element():
    reader = NamedText({"AXRole": "AXStaticText", "AXValue": "Delete"})

    assert pointwords.name_at(reader, 7, POINT[0], POINT[1]) == "Delete"
