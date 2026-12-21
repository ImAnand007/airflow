from __future__ import annotations

import pytest

from runtime.scrollarea import ScrollArea, areas_around
from tests.support.axfakes import CountingAX

WINDOW = {
    "sidebar": {"AXRole": "AXScrollArea", "AXVerticalScrollBar": "bar"},
    "bar": {"AXValue": 0.0, "AXMinValue": 0.0, "AXMaxValue": 1.0},
    "outline": {"AXRole": "AXOutline", "AXParent": "sidebar"},
    "general": {"AXRole": "AXRow", "AXParent": "outline"},
    "sound": {"AXRole": "AXRow", "AXParent": "outline"},
    "files": {"AXRole": "AXScrollArea"},
    "table": {"AXRole": "AXTable", "AXParent": "files"},
    "report": {"AXRole": "AXRow", "AXParent": "table"},
    "toolbar": {"AXRole": "AXToolbar", "AXParent": None},
    "tab": {"AXRole": "AXRadioButton", "AXParent": "toolbar"},
}


class Actions(CountingAX):
    def __init__(self, answer: int | tuple[int] = 0, **bar: float) -> None:
        super().__init__({**WINDOW, "bar": {**WINDOW["bar"], **bar}})
        self.AS, self.answer, self.performed = self, answer, []

    def AXUIElementPerformAction(self, handle: str, action: str) -> int | tuple[int]:
        self.performed.append((handle, action))
        return self.answer


def test_the_areas_of_some_rows_are_found_once_each_in_order() -> None:
    window = Actions()

    found = areas_around(window, ["general", "sound", "tab", "report"])

    assert [area.handle for area in found] == ["sidebar", "files"]


@pytest.mark.parametrize("answer", [0, (0,)])
def test_an_area_moves_by_its_own_action(answer: int | tuple[int]) -> None:
    window = Actions(answer, AXValue=0.5)

    assert ScrollArea(window, "sidebar").turn("down") and ScrollArea(window, "sidebar").turn("up")
    assert window.performed == [("sidebar", "AXScrollDownByPage"), ("sidebar", "AXScrollUpByPage")]


@pytest.mark.parametrize(("value", "direction"), [(0.0, "up"), (1.0, "down")])
def test_an_area_at_its_end_is_not_asked(value: float, direction: str) -> None:
    window = Actions(AXValue=value)

    assert not ScrollArea(window, "sidebar").turn(direction)
    assert window.performed == []


def test_an_area_that_refuses_the_action_did_not_move() -> None:
    assert not ScrollArea(Actions(-25206), "sidebar").turn("down")
    assert ScrollArea(Actions(), "files").turn("down")


class LongList(Actions):
    """A list that shows 100 points at a time, refuses the page action and obeys its scroll bar."""

    def __init__(self, length: float, **bar: float) -> None:
        super().__init__(-25205, **bar)
        self.nodes["sidebar"] |= {"AXFrame": [0, 0, 90, 100], "AXContents": ["outline"]}
        self.nodes["outline"] |= {"AXFrame": [0, 0, 90, 100], "AXChildren": ["general", "sound"]}
        self.nodes["general"] |= {"AXFrame": [0, 0, 90, 20]}
        self.nodes["sound"] |= {"AXFrame": [0, length - 20, 90, 20]}

    def set_attr(self, element: str, name: str, value: object) -> int:
        self.nodes[element][name] = value
        return 0


@pytest.mark.parametrize(("length", "start", "direction", "end"), [
    (500, 0.0, "down", 0.25), (500, 0.5, "up", 0.25), (500, 0.9, "down", 1.0), (150, 0.0, "down", 1.0),
])
def test_a_list_that_refuses_the_action_moves_one_page_by_its_scroll_bar(
        length: float, start: float, direction: str, end: float) -> None:
    window = LongList(length, AXValue=start)

    assert ScrollArea(window, "sidebar").turn(direction)
    assert window.nodes["bar"]["AXValue"] == end


def test_a_list_that_shows_all_of_itself_does_not_move() -> None:
    assert not ScrollArea(LongList(100), "sidebar").turn("down")
