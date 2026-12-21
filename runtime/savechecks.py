from __future__ import annotations

import os

from .savefiles import SaveTarget, appended_extension
from .snapshot import Element, Snapshot

TEXT_FIELD_ROLES = ("AXTextField", "AXSearchField", "AXComboBox")
PLACE_ROLES = ("AXPopUpButton", "AXMenuButton")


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


def holds(snapshot: Snapshot, handle: object) -> bool:
    """Whether a snapshot holds the element with this handle."""
    return handle is not None and any(element.handle == handle for element in snapshot.elements)


def names_file(snapshot: Snapshot, name: str) -> bool:
    """Whether a dialog names the file a request asked for."""
    return any(name in text for text in snapshot.texts)


def name_matches(shown: str, name: str) -> bool:
    """Whether the panel holds the name asked for, allowing the one extension either side adds:
    the app appends its own, or the panel hides the requested one."""
    return shown == name or bool(appended_extension(shown, name) or appended_extension(name, shown))


def shows_folder(snapshot: Snapshot, folder: str) -> bool:
    """Whether the panel shows the folder asked for. Only a control that shows a path is judged:
    a folder's display name can differ from its last path component, so it is not judged."""
    places = [text for text in _places(snapshot) if os.sep in text]
    if not places:
        return True

    return any(os.path.basename(folder) in place for place in places)


def refusal(panel: Snapshot | None, shown: str | None, target: SaveTarget) -> str | None:
    """What stops the panel from writing the file that was asked for, or None."""
    if panel is None or shown is None:
        return "focus_lost"
    if not shows_folder(panel, target.folder):
        return "folder_lost"
    if not name_matches(shown, target.name):
        return "name_changed"

    return None


def _places(snapshot: Snapshot) -> list[str]:
    """What the panel's own controls show for its location."""
    return [text for element in snapshot.elements if element.role in PLACE_ROLES
            for text in (element.value, element.label) if text]
