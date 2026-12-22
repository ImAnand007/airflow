from __future__ import annotations

from runtime.host.recognition import the_focused
from runtime.host.windowstack import floating_with_the_focus, sheet_of, windows_of

PID = 7


def info(number: int, layer: int, frame: tuple[float, float, float, float], pid: int = PID) -> dict[str, object]:
    sides = dict(zip(("X", "Y", "Width", "Height"), frame, strict=True))

    return {"kCGWindowNumber": number, "kCGWindowLayer": layer, "kCGWindowOwnerPID": pid, "kCGWindowBounds": sides}


MAIN, OFFER = (157.0, 69.0, 1198.0, 799.0), (578.0, 230.0, 356.0, 506.0)
STACK = [info(1, 101, (0, 0, 200, 300)), info(2, 25, (900, 0, 90, 90)), info(3, 8, OFFER), info(4, 0, MAIN),
         info(5, 0, (0, 0, 40, 30)), info(6, 0, MAIN, pid=9)]


def test_the_windows_of_a_process_are_told_from_the_ones_that_float_over_them() -> None:
    assert windows_of(STACK, PID) == ([(4, list(MAIN))], [(3, list(OFFER))])


def test_a_floating_window_is_the_one_in_front_only_while_it_is_focused() -> None:
    _, floating = windows_of(STACK, PID)

    assert floating_with_the_focus(floating, [578.4, 230.0, 356.0, 506.0]) == (3, list(OFFER))
    assert floating_with_the_focus(floating, list(MAIN)) is None and floating_with_the_focus(floating, None) is None


class Tree:
    def __init__(self, children: dict[str, list[str]]) -> None:
        self.children = children

    def AXUIElementCopyAttributeValue(self, element: str, name: str, out: None) -> tuple[int, object]:
        if name == "AXChildren":
            return 0, self.children.get(element)

        return 0, "AXSheet" if element.endswith("sheet") else "AXToolbar"


def test_the_sheet_of_a_window_is_found_among_its_children() -> None:
    assert sheet_of(Tree({"window": ["bar", "save sheet"]}), "window") == "save sheet"
    assert sheet_of(Tree({"window": ["bar"]}), "window") is None


def test_a_sheet_that_another_sheet_opened_is_the_one_being_worked_in() -> None:
    tree = Tree({"window": ["bar", "save sheet"], "save sheet": ["fields", "question sheet"]})

    assert sheet_of(tree, "window") == "question sheet"


def test_a_tree_of_sheets_that_never_ends_is_not_followed_forever() -> None:
    assert sheet_of(Tree({"window": ["save sheet"], "save sheet": ["save sheet"]}), "window") == "save sheet"


def test_a_question_inside_the_frame_of_its_panel_is_the_window_in_front() -> None:
    question, panel = (12, [470.0, 330.0, 260.0, 220.0]), (11, [360.0, 300.0, 480.0, 260.0])

    assert the_focused([question, panel, (4, list(MAIN))], question[1]) == question
