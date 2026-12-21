from __future__ import annotations

from runtime.desktopstate import NotificationMetadata
from runtime.host import axevents


def test_metadata_keeps_role_subrole_and_window_title_only() -> None:
    metadata = axevents.metadata_from_attributes(
        {"AXRole": "AXWindow", "AXSubrole": "AXDialog", "AXTitle": "Save changes", "AXValue": "secret"}
    )

    assert metadata == NotificationMetadata(role="AXWindow", subrole="AXDialog", window="Save changes")


def test_sheet_metadata_names_its_window_and_drops_unrelated_attributes() -> None:
    metadata = axevents.metadata_from_attributes(
        {"AXRole": "AXSheet", "AXSubrole": "", "AXTitle": "Save", "AXDescription": "private text"}
    )

    assert metadata == NotificationMetadata(role="AXSheet", subrole="", window="Save")


def test_child_element_metadata_has_no_window_unless_resolved() -> None:
    metadata = axevents.metadata_from_attributes(
        {"AXRole": "AXButton", "AXSubrole": "", "AXTitle": "Done"}
    )

    assert metadata == NotificationMetadata(role="AXButton", subrole="", window=None)


def test_unsupported_native_attributes_fail_closed_to_empty_metadata() -> None:
    def failing(element: object, names: tuple[str, ...]) -> dict:
        raise RuntimeError("element gone")

    assert axevents.describe_element(object(), "AXValueChanged", failing) == NotificationMetadata()


def test_description_reads_the_window_of_a_child_from_the_injected_reader() -> None:
    def reader(element: object, names: tuple[str, ...]) -> dict:
        if element == "child":
            return {"AXRole": "AXButton", "AXSubrole": "", "AXTitle": "Done", "AXWindow": "window"}
        if element == "window":
            return {"AXRole": "AXWindow", "AXSubrole": "", "AXTitle": "Notes"}
        raise RuntimeError("unknown element")

    metadata = axevents.describe_element("child", "AXValueChanged", reader)

    assert metadata == NotificationMetadata(
        role="AXButton", subrole="", window="Notes", window_id="window"
    )


def test_description_keeps_the_exact_window_id_for_same_title_windows() -> None:
    def reader(element: object, names: tuple[str, ...]) -> dict:
        if element == "child":
            return {"AXRole": "AXButton", "AXSubrole": "", "AXTitle": "Done", "AXWindow": "window-a"}
        if element == "window-a":
            return {"AXRole": "AXWindow", "AXSubrole": "", "AXTitle": "Same"}
        raise RuntimeError("unknown element")

    metadata = axevents.describe_element("child", "AXValueChanged", reader)

    assert metadata.window == "Same"
    assert metadata.window_id == "window-a"


def test_missing_element_needs_no_platform_read() -> None:
    assert axevents.describe_element(None, "AXLayoutComplete") == NotificationMetadata()
