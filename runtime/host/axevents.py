from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace

from ..desktopstate.schema import NotificationMetadata

ROLE_ATTRIBUTES = ("AXRole", "AXSubrole", "AXTitle", "AXWindow")
DIALOG_ROLES = frozenset({"AXSheet", "AXDialog"})
DIALOG_SUBROLES = frozenset({"AXDialog", "AXSystemDialog", "AXSheet"})


def metadata_from_attributes(
    values: Mapping[str, object], window_id: object | None = None
) -> NotificationMetadata:
    """Build minimal notification metadata from raw accessibility attributes."""
    role = _text(values.get("AXRole"))
    subrole = _text(values.get("AXSubrole"))
    window = _window_title(values, role, subrole)
    exact = window_id if window_id is not None else values.get("AXWindowNumber")

    return NotificationMetadata(role=role, subrole=subrole, window=window, window_id=exact)


def describe_element(
    element: object,
    notification: str,
    reader: Callable[[object, tuple[str, ...]], Mapping[str, object]] | None = None,
) -> NotificationMetadata:
    """Read only role, subrole and window metadata for one accessibility notification."""
    if element is None or not isinstance(notification, str):
        return NotificationMetadata()

    read = reader if reader is not None else _read_application_services_attributes
    values = _read_values(read, element, ROLE_ATTRIBUTES)
    metadata = metadata_from_attributes(values)
    if _names_a_window(metadata):
        return replace(metadata, window_id=element)

    return _with_parent_window(metadata, values, read)


def _window_title(values: Mapping[str, object], role: str, subrole: str) -> str | None:
    explicit = _text(values.get("AXWindowTitle"))
    if explicit:
        return explicit
    if _names_a_window(NotificationMetadata(role=role, subrole=subrole)):
        title = _text(values.get("AXTitle"))
        return title or None
    return None


def _names_a_window(metadata: NotificationMetadata) -> bool:
    return (metadata.role in DIALOG_ROLES or metadata.role == "AXWindow"
            or metadata.subrole in DIALOG_SUBROLES)


def _with_parent_window(
    metadata: NotificationMetadata,
    values: Mapping[str, object],
    read: Callable[[object, tuple[str, ...]], Mapping[str, object]],
) -> NotificationMetadata:
    window_element = values.get("AXWindow")
    if window_element is None:
        return metadata

    window_values = _read_values(read, window_element, ("AXTitle",))
    title = _text(window_values.get("AXTitle"))
    return replace(metadata, window=title or None, window_id=window_element)


def _read_values(
    read: Callable[[object, tuple[str, ...]], Mapping[str, object]],
    element: object,
    names: tuple[str, ...],
) -> Mapping[str, object]:
    try:
        values = read(element, names)
    except Exception:  # an element can disappear while its notification is read
        return {}

    return values if isinstance(values, Mapping) else {}


def _read_application_services_attributes(element: object, names: tuple[str, ...]) -> dict[str, object]:
    try:
        import ApplicationServices as accessibility
    except ImportError:
        return {}

    values: dict[str, object] = {}
    for name in names:
        value = _copy_attribute(accessibility, element, name)
        if value is not None:
            values[name] = value

    return values


def _copy_attribute(accessibility: object, element: object, name: str) -> object | None:
    try:
        result = accessibility.AXUIElementCopyAttributeValue(element, name, None)
    except Exception:  # a vanished element or unsupported attribute is no metadata
        return None
    if not isinstance(result, tuple) or len(result) < 2:
        return None
    error, value = result[0], result[1]
    if error != 0:
        return None

    return value


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""
