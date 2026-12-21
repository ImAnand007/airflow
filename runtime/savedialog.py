from __future__ import annotations

from collections.abc import Callable, Sequence

from . import axtree, savechecks
from .snapshot import Element, Snapshot

PARENT_ATTRIBUTE = "AXParent"
ROLE_ATTRIBUTE = "AXRole"
IDENTIFIER_ATTRIBUTE = "AXIdentifier"
SHEET_ROLE = "AXSheet"
BUTTON_ROLE = "AXButton"
CLOSE_SUBROLES = ("AXCloseButton", "AXCancelButton")
DIALOG_DEPTH_LIMIT = 8
NAME_FIELD = "name"
GO_TO_FOLDER_FIELD = "go_to_folder"
CHOOSER = "chooser"


def panel_field_identifier(field_name: str) -> str:
    """The identifier the system's own panel gives the field called `field_name`, or "" when the
    platform names none: the field is then found by its role in the panel."""
    try:
        from . import host
        return host.current().screen.panel_field_identifier(field_name)
    except Exception:  # noqa: BLE001  a platform that cannot say names no field
        return ""


def attribute(reader: object, handle: object, name: str) -> object:
    """One attribute of an element, or None when the app cannot answer it."""
    if handle is None:
        return None
    try:
        return reader.ax.attr(handle, name)
    except Exception:  # noqa: BLE001  an attribute the app cannot answer is not there
        return None


def dialog(reader: object, should_stop: Callable[[], bool]) -> Snapshot | None:
    """The dialog in front as it is now, or None when there is none or the stop was asked for."""
    if should_stop():
        return None
    snapshot = axtree.capture(reader, menus=False)

    return snapshot if snapshot.dialog else None


def ancestors(reader: object, handle: object) -> list:
    """An element and up to DIALOG_DEPTH_LIMIT of the elements it is inside, nearest first."""
    chain: list = []
    while handle is not None and len(chain) <= DIALOG_DEPTH_LIMIT:
        chain.append(handle)
        handle = attribute(reader, handle, PARENT_ATTRIBUTE)

    return chain


def sheet_around(reader: object, handle: object) -> object | None:
    """The nearest sheet an element sits in, or None when it sits in none."""
    for candidate in ancestors(reader, handle):
        if attribute(reader, candidate, ROLE_ATTRIBUTE) == SHEET_ROLE:
            return candidate

    return None


def sits_in(reader: object, handle: object, container: object) -> bool:
    """Whether an element is inside a container, whatever it is nested through."""
    return container is not None and container in ancestors(reader, handle)


def name_field(reader: object, snapshot: Snapshot | None) -> Element | None:
    """The field a panel names as its own, else the first focused field it holds."""
    fields = savechecks.focused_fields(snapshot)
    named = _named_field(reader, fields, panel_field_identifier(NAME_FIELD))
    if named is not None:
        return named

    return fields[0] if fields else None


def is_save_panel(reader: object, snapshot: Snapshot) -> bool:
    """Whether the dialog of a read is the system's own panel to save a file."""
    return bool(snapshot.dialog) and _named_field(
        reader, savechecks.focused_fields(snapshot), panel_field_identifier(NAME_FIELD)) is not None


def is_file_chooser(reader: object, snapshot: Snapshot) -> bool:
    """Whether the window of a read is the system's own panel to choose a file to open."""
    identifier = panel_field_identifier(CHOOSER)
    window = snapshot.binding.window if snapshot.binding is not None else None

    return bool(identifier and snapshot.dialog) and attribute(reader, window, IDENTIFIER_ATTRIBUTE) == identifier


def _named_field(reader: object, fields: Sequence[Element], identifier: str) -> Element | None:
    """The field of these that carries the identifier, or None when there is none."""
    if not identifier:
        return None

    return next((element for element in fields
                 if attribute(reader, element.handle, IDENTIFIER_ATTRIBUTE) == identifier), None)


def focused_field(reader: object, snapshot: Snapshot | None, name_handle: object,
                  handle: object = None) -> Element | None:
    """The focused text field inside the save panel a name field belongs to, directly or in a
    sheet that panel opened, only while the keyboard is in it and it is not protected."""
    field = savechecks.focused_text(snapshot)
    if field is None or (handle is not None and field.handle != handle):
        return None
    if not sits_in(reader, field.handle, sheet_around(reader, name_handle)):
        return None

    return field


def folder_field(reader: object, snapshot: Snapshot | None, name_handle: object) -> Element | None:
    """The path field of a sheet the save panel opened: the one the system names as its own, else
    the focused field of that sheet, or None."""
    sheet = sheet_around(reader, name_handle)
    named = _named_field(reader, savechecks.text_fields(snapshot), panel_field_identifier(GO_TO_FOLDER_FIELD))
    if named is not None and named.handle != name_handle and sits_in(reader, named.handle, sheet):
        return named

    field = focused_field(reader, snapshot, name_handle)

    return None if field is None or field.handle == name_handle else field


def close_button(snapshot: Snapshot | None) -> object | None:
    """A sheet's close button, found by walking the buttons it holds."""
    if snapshot is None:
        return None
    for element in snapshot.elements:
        if element.role == BUTTON_ROLE and element.subrole in CLOSE_SUBROLES:
            return element.handle

    return None
