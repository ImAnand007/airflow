import pytest

from runtime.actions import parse_line
from runtime.revision import is_same_element
from runtime.snapshot import Element, Snapshot


def _drawing() -> Snapshot:
    surface = Element(1, "AXImage", "canvas", "", handle=1, in_web=True)
    button = Element(2, "AXButton", "button", "Zoom", handle=2)

    return Snapshot(app={"pid": 4}, elements=[surface, button])


@pytest.mark.parametrize("line", ["press #1 10 10", "drag #1 10 10 30 30", "menu #1 40 50", "drag #2 #1"])
def test_stable_handles_cannot_validate_a_changed_drawing(line: str) -> None:
    assert not is_same_element(_drawing(), _drawing(), parse_line(line))


def test_a_named_button_can_still_be_revalidated() -> None:
    assert is_same_element(_drawing(), _drawing(), parse_line("press #2"))
