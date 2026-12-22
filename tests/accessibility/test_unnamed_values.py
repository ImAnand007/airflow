from __future__ import annotations

import pytest

from tests.accessibility.test_widgets import read, window


@pytest.mark.parametrize("node, line", [
    ({"AXRole": "AXSlider", "AXValue": 0.033, "AXMinValue": 0, "AXMaxValue": 24},
     '#1 slider "" = "0.033" range 0..24'),
    ({"AXRole": "AXIncrementor", "AXValue": 3}, '#1 stepper "" = "3"'),
    ({"AXRole": "AXPopUpButton", "AXValue": "Rich Text"}, '#1 popup "" = "Rich Text" pick'),
])
def test_a_control_with_a_value_and_no_name_is_shown_by_its_value(node: dict[str, object], line: str) -> None:
    nodes = window(["control"])
    nodes["control"] = {**node, "AXFrame": [10, 10, 200, 20]}

    assert read(nodes).get(1).line(values=True) == line


def test_a_control_with_no_name_and_no_value_is_still_left_out() -> None:
    nodes = window(["choice", "button"])
    nodes["choice"] = {"AXRole": "AXPopUpButton", "AXValue": "", "AXFrame": [10, 10, 200, 20]}
    nodes["button"] = {"AXRole": "AXButton", "AXFrame": [10, 40, 200, 20]}

    assert read(nodes).elements == []
