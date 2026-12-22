import pytest

from runtime.actions import parse
from runtime.axtree import Element, Snapshot
from runtime.revision import is_same_element


@pytest.mark.parametrize(("was_enabled", "is_enabled", "is_same"), [(False, True, True), (True, False, False)])
def test_a_control_the_step_before_enabled_is_still_the_one_the_line_names(
        was_enabled: bool, is_enabled: bool, is_same: bool) -> None:
    def save(enabled: bool) -> Snapshot:
        return Snapshot(app={"bundle_id": "x"}, window="w",
                        elements=[Element(1, "AXButton", "button", "Save", enabled=enabled, handle="save")])

    assert is_same_element(save(was_enabled), save(is_enabled), parse("press #1")[0]) is is_same
