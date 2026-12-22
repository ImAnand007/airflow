from __future__ import annotations

import pytest

from runtime import clickedagain
from runtime.snapshot import Element, Snapshot
from tests.support.keyfakes import LiveReader

FRAME = [10.0, 20.0, 80.0, 20.0]
SCREEN = Snapshot({"name": "Browser", "bundle_id": "org.example.browser", "pid": 3}, "Sheet", [])


def cell() -> Element:
    return Element(1, "AXCell", "cell", "B5", handle="old", frame=list(FRAME), in_web=True)


@pytest.fixture
def reader() -> LiveReader:
    reader = LiveReader()
    reader.ax.says("new", AXRole="AXCell", AXDescription="B5", AXEnabled=True, AXFrame=list(FRAME))
    reader.ax.says("words", AXRole="AXStaticText", AXValue="B5", AXParent="new")
    reader.ax.element_at = lambda *_: "words"
    return reader


def test_a_cell_that_its_click_drew_again_is_the_one_under_the_point(reader: LiveReader) -> None:
    element = cell()
    clickedagain.find_again(reader, element, SCREEN)

    assert element.handle == "new"


def test_a_cell_that_is_still_there_is_kept(reader: LiveReader) -> None:
    reader.ax.says("old", AXRole="AXCell", AXDescription="B5", AXEnabled=True)
    element = cell()
    clickedagain.find_again(reader, element, SCREEN)

    assert element.handle == "old"


@pytest.mark.parametrize("change", [{"AXDescription": "C5"}, {"AXFrame": [10.0, 60.0, 80.0, 20.0]}])
def test_another_cell_under_the_point_is_not_taken_for_it(reader: LiveReader, change: dict[str, object]) -> None:
    reader.ax.says("new", **{"AXRole": "AXCell", "AXDescription": "B5", "AXEnabled": True, "AXFrame": list(FRAME), **change})
    element = cell()
    clickedagain.find_again(reader, element, SCREEN)

    assert element.handle == "old"
