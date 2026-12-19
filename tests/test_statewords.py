from __future__ import annotations

from runtime.axtree import Element, is_on


def test_the_planners_list_says_which_tab_is_showing_and_which_box_is_ticked():
    tab = Element(3, "AXRadioButton", "radio", "Open and Save", selected=True)
    other = Element(4, "AXRadioButton", "radio", "New Document")
    box = Element(5, "AXCheckBox", "checkbox", "Reading", selected=True)

    assert tab.line(values=True) == '#3 radio "Open and Save" selected'
    assert other.line(values=True) == '#4 radio "New Document"'
    assert box.line(values=True) == '#5 checkbox "Reading" checked'
    assert tab.line() == '#3 radio "Open and Save"'              # the selector's form stays as it was trained
    assert is_on("AXRadioButton", 1) and is_on("AXCheckBox", True) and is_on("AXSwitch", "1")
    assert not is_on("AXRadioButton", 0) and not is_on("AXButton", 1) and not is_on("AXCheckBox", None)
