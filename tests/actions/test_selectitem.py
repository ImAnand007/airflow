from __future__ import annotations

import pytest

from runtime.selectitem import select_icon
from runtime.snapshot import Element

PARENTS = {"picture": "box", "box": "section", "section": "list", "list": "window"}


class Window:
    """A list of pictures in boxes, that takes only what it holds."""

    def __init__(self, holds: str = "box", selection: list[str] | None = None) -> None:
        self.holds, self.selection = holds, selection
        self.sent: list[list[str]] = []

    def attr(self, element: object, name: str) -> object:
        return name == "AXSelected" and self.selection == [self.holds]

    def attr_raw(self, element: object, name: str) -> object:
        if name == "AXParent":
            return PARENTS.get(str(element))

        return self.selection if element == "list" else None

    def set_attr(self, element: object, name: str, value: object) -> int:
        assert element == "list" and name == "AXSelectedChildren" and isinstance(value, list)
        self.sent.append(value)
        self.selection = value

        return 0


def _picture(role: str = "AXImage", in_web: bool = False) -> Element:
    return Element(1, role, "icon", "letter.txt", handle="picture", in_web=in_web)


@pytest.mark.parametrize("holds", ["box", "picture"])
def test_a_picture_is_selected_by_the_list_that_holds_it(holds: str) -> None:
    window = Window(holds, [])

    assert select_icon(_picture(), window, lambda _: None)
    assert window.selection == [holds]


@pytest.mark.parametrize("picture", [_picture("AXButton"), _picture(in_web=True)])
def test_what_is_not_a_picture_of_the_app_is_pressed_as_usual(picture: Element) -> None:
    window = Window(selection=[])

    assert not select_icon(picture, window, lambda _: None) and not window.sent


def test_a_picture_that_is_in_no_list_is_pressed_as_usual() -> None:
    window = Window(selection=None)

    assert not select_icon(_picture(), window, lambda _: None) and not window.sent


def test_a_list_that_does_not_take_it_is_not_believed() -> None:
    window = Window("something else", [])

    assert not select_icon(_picture(), window, lambda _: None)


class SilentWindow(Window):
    """A list in sections, whose items never say that they are selected."""

    def attr(self, element: object, name: str) -> object:
        return "AXList" if name == "AXRole" and element in ("section", "list") else None


def test_an_item_that_never_says_it_is_selected_is_believed_when_its_list_says_so() -> None:
    window = SilentWindow("box", [])
    item = Element(1, "AXGroup", "icon", "Beach", handle="box")

    assert select_icon(item, window, lambda _: None)
    assert window.sent == [["box"]]                      # the section around it is never the selection
