from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.revision import is_same_element
from runtime.session_policy import window_signature


@pytest.mark.parametrize("role,kind,state", [
    ("AXCheckBox", "checkbox", "selected"),
    ("AXSwitch", "switch", "selected"),
    ("AXMenuItem", "menuitem", "marked"),
])
def test_another_press_needs_a_new_decision_when_the_toggle_changed(role: str, kind: str, state: str) -> None:
    item = Element(1, role, kind, "Option", handle="item")
    before = Snapshot(app={"pid": 7}, elements=[item])
    changed = replace(before, elements=[replace(item, **{state: True})])
    press = parse_line("press #1")

    assert is_same_element(before, before, press)
    assert not is_same_element(before, changed, press)
    assert window_signature(before) != window_signature(changed)
