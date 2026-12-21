from __future__ import annotations

from .snapshot import Element, Snapshot

TEXT_FIELD_ROLES = ("AXTextField", "AXSearchField", "AXComboBox")


def focused_fields(snapshot: Snapshot | None) -> list[Element]:
    """The focused, unprotected text fields of a snapshot, in reading order."""
    if snapshot is None:
        return []

    return [element for element in snapshot.elements
            if element.focused and element.role in TEXT_FIELD_ROLES and not element.secure]


def focused_text(snapshot: Snapshot | None) -> Element | None:
    """The first focused text field of a snapshot, or None."""
    fields = focused_fields(snapshot)

    return fields[0] if fields else None
