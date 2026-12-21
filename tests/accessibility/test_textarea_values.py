from __future__ import annotations

import pytest

from runtime import axtree
from tests.support.axfakes import CountingAX, FakeReader


def read(client: str, **attributes: object) -> axtree.Element:
    node: dict[str, object] = {
        "AXRole": "AXTextArea", "AXTitle": "Body", "AXFrame": [10, 10, 200, 100],
        "AXFocused": True, "AXValue": "Sample body",
    }
    node.update(attributes)
    nodes = {
        "app": {"AXFocusedWindow": "win", "AXMenuBar": None},
        "win": {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow", "AXTitle": "Notes",
                "AXFrame": [0, 0, 900, 600], "AXChildren": [client]},
        client: node,
    }
    snapshot = axtree.capture(FakeReader(CountingAX(nodes)), menus=False)

    return next(element for element in snapshot.elements if element.role == "AXTextArea")


@pytest.mark.parametrize(("attributes", "expected_value", "expected_lossy"), [
    ({}, "Sample body", False),
    ({"AXValue": "draft\nsample"}, "draft sample", True),
    ({"AXValue": "  draft   sample  "}, "draft sample", True),
    ({"AXValue": "\u200edraft"}, "draft", True),
    ({"AXValue": None}, "", True),
    ({"AXValue": 42}, "42", True),
    ({"AXValue": "x" * 80}, "x" * 80, False),
    ({"AXValue": "x" * 81}, "x" * 80, True),
])
def test_native_textarea_display_value_reports_a_lossy_raw_value(
        attributes: dict[str, object], expected_value: str, expected_lossy: bool) -> None:
    element = read("editor", **attributes)

    assert element.value == expected_value
    assert element.has_lossy_value is expected_lossy


def test_secure_native_textarea_is_lossy_and_hides_its_value() -> None:
    element = read("editor", AXValue="secret", AXSubrole="AXSecureTextField")

    assert element.kind == "securefield"
    assert element.value == ""
    assert element.has_lossy_value


def test_web_textarea_values_are_not_marked_as_native_lossy_values() -> None:
    node = {"AXRole": "AXTextArea", "AXTitle": "Body", "AXFrame": [10, 10, 200, 100],
            "AXFocused": True, "AXValue": "draft\nsample"}
    nodes = {
        "app": {"AXFocusedWindow": "win", "AXMenuBar": None},
        "win": {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow", "AXTitle": "Browser",
                "AXFrame": [0, 0, 900, 600], "AXChildren": ["web"]},
        "web": {"AXRole": "AXWebArea", "AXURL": "https://example.org/", "AXFrame": [0, 0, 900, 600],
                "AXChildren": ["editor"]},
        "editor": node,
    }
    snapshot = axtree.capture(FakeReader(CountingAX(nodes)), menus=False)
    element = next(item for item in snapshot.elements if item.role == "AXTextArea")

    assert element.in_web
    assert element.value == "draft sample"
    assert not element.has_lossy_value
