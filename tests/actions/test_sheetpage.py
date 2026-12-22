from __future__ import annotations

from runtime import axtree
from runtime.actions import parse_line
from runtime.executor import DONE, STALE, Executor
from runtime.result import Result
from runtime.safety import AllowAll

from tests.support.axfakes import FakeReader
from tests.support.menufakes import FakeAX, Hands

AREA = [0, 0, 600, 400]
PID = 41


class IndexedAX(FakeAX):
    """A host whose list of children can be asked for one by its place, as the system's own can."""

    def attr_raw(self, handle: object, name: str) -> object:
        return self.attr(handle, name) if name == "AXChildren" else super().attr_raw(handle, name)


def page(url: str, button: str) -> dict[str, object]:
    return {"AXRole": "AXWebArea", "AXURL": url, "AXFrame": AREA, "AXChildren": [button]}


def window_over(children: list[str], **nodes: dict[str, object]) -> FakeAX:
    return IndexedAX({
        f"app{PID}": {"AXRole": "AXApplication", "AXFocusedWindow": "window"},
        "window": {"AXRole": "AXWindow", "AXTitle": "Accounts", "AXFrame": AREA, "AXChildren": children},
        "continue": {"AXRole": "AXButton", "AXTitle": "Continue", "AXFrame": [20, 40, 80, 20], "AXEnabled": True},
        **nodes})


def sign_in_sheet() -> FakeAX:
    return window_over(
        ["close", "list", "sheet"],
        close={"AXRole": "AXButton", "AXTitle": "Close", "AXFrame": [5, 5, 12, 12]},
        list={"AXRole": "AXList", "AXFrame": AREA},
        sheet={"AXRole": "AXSheet", "AXFrame": AREA, "AXChildren": ["page"]},
        page=page("https://login.example.org/", "continue"))


def scrolled_messages() -> FakeAX:
    return window_over(
        ["table"],
        table={"AXRole": "AXTable", "AXFrame": AREA, "AXChildren": ["first", "second"], "AXVisibleRows": ["second"]},
        first={"AXRole": "AXRow", "AXFrame": [0, -400, 600, 400]},
        second={"AXRole": "AXRow", "AXFrame": AREA, "AXChildren": ["page"]},
        page=page("https://mail.example.org/", "continue"))


def press_continue(accessibility: FakeAX, screen: axtree.Snapshot) -> Result:
    button = next(element for element in screen.elements if element.kind == "button" and element.label == "Continue")

    return Executor(FakeReader(accessibility), AllowAll(), input_device=Hands()).run(
        parse_line(f"press #{button.id}"), screen, "en")


def test_a_control_of_a_page_inside_a_sheet_is_pressed() -> None:
    accessibility = sign_in_sheet()

    pressed = press_continue(accessibility, axtree.capture(FakeReader(accessibility), menus=False))

    assert pressed.status == DONE and ("continue", "AXPress") in accessibility.AS.performed


def test_a_control_of_a_page_inside_a_scrolled_list_is_pressed() -> None:
    accessibility = scrolled_messages()

    pressed = press_continue(accessibility, axtree.capture(FakeReader(accessibility), menus=False))

    assert pressed.status == DONE and ("continue", "AXPress") in accessibility.AS.performed


def test_a_page_that_left_its_sheet_is_not_acted_on() -> None:
    accessibility = sign_in_sheet()
    screen = axtree.capture(FakeReader(accessibility), menus=False)
    accessibility.nodes["sheet"]["AXChildren"] = ["other"]
    accessibility.nodes["other"] = page("https://login.example.org/", "continue")

    pressed = press_continue(accessibility, screen)

    assert pressed.status == STALE and not accessibility.AS.performed


def test_a_page_whose_sheet_closed_is_not_acted_on() -> None:
    accessibility = sign_in_sheet()
    screen = axtree.capture(FakeReader(accessibility), menus=False)
    accessibility.nodes["window"]["AXChildren"] = ["close", "list"]

    pressed = press_continue(accessibility, screen)

    assert pressed.status == STALE and not accessibility.AS.performed
