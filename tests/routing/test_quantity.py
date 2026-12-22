from __future__ import annotations

import pytest

from runtime.quantity import is_beyond_a_press
from runtime.snapshot import Element, Snapshot

SCREEN = Snapshot(app={"name": "Editor"}, elements=[
    Element(1, "AXMenuItem", "menu", "Edit > Cut"), Element(2, "AXButton", "button", "7"),
    Element(3, "AXButton", "button", "Channel 12"), Element(4, "AXTextField", "textfield", "Size", value="30")])


@pytest.mark.parametrize(("code", "text", "is_beyond"), [
    ("es", "cortá el video a los 5 segundos", True), ("es", "cortá el video a los cinco segundos", True),
    ("en", "cut the video at 5 seconds", True), ("en", "make it twenty points", True),
    ("es", "cortá", False), ("en", "press 7", False), ("es", "apretá el siete", False), ("en", "open channel 12", False),
    ("es", "apretá uno de los botones", False), ("en", "cut one", False)])
def test_an_amount_that_no_control_names_is_more_than_one_press(code: str, text: str, is_beyond: bool) -> None:
    assert is_beyond_a_press(text, code, SCREEN) is is_beyond


def test_nothing_is_known_with_no_screen() -> None:
    assert not is_beyond_a_press("cut at 5 seconds", "en", None)
