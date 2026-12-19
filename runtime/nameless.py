from __future__ import annotations

from collections.abc import Mapping

from . import host
from .host import ScreenReader

PRESSABLE_ROLES = frozenset({
    "AXButton", "AXImage", "AXCheckBox", "AXRadioButton", "AXMenuButton",
    "AXPopUpButton", "AXDisclosureTriangle", "AXCell", "AXLink", "AXSlider",
})

_ATTRIBUTES = ("AXRole", "AXTitle", "AXDescription", "AXHelp", "AXValue")
_NAMING_ATTRIBUTES = ("AXTitle", "AXDescription", "AXHelp")
_BOOLEAN_STATES = frozenset({"true", "false"})


def nameless_control_at(reader: object, pid: int, x: float, y: float,
                        screen: ScreenReader | None = None) -> bool:
    """Whether what accessibility finds at a point is a pressable control without a name.

    Args:
        reader: The caller's reader, used only when it itself can hit-test and read attributes.
        pid: Process of the app whose control is checked.
        x: Screen point on the horizontal axis.
        y: Screen point on the vertical axis.
        screen: Injected accessibility adapter; the current host screen is used when omitted.
    """
    adapter = _resolve_screen(reader, screen)
    if not _has_hit_testing(adapter):
        return False

    attributes = _attributes_at(adapter, pid, x, y)
    if attributes is None:
        return False

    return _is_nameless(attributes)


def _resolve_screen(reader: object, screen: ScreenReader | None) -> object | None:
    if screen is not None:
        return screen
    if _has_hit_testing(reader):
        return reader
    try:
        return host.current().screen
    except (AttributeError, NotImplementedError):
        return None


def _has_hit_testing(screen: object | None) -> bool:
    if screen is None:
        return False
    return callable(getattr(screen, "element_at", None)) and callable(getattr(screen, "attrs", None))


def _attributes_at(screen: object, pid: int, x: float, y: float) -> Mapping[str, object] | None:
    try:
        handle = getattr(screen, "element_at")(pid, float(x), float(y))
        if handle is None:
            return None
        attributes = getattr(screen, "attrs")(handle, _ATTRIBUTES)
    except (AttributeError, ImportError, OSError, RuntimeError, TypeError, ValueError):
        return None

    if not isinstance(attributes, Mapping):
        return None
    return attributes


def _is_nameless(attributes: Mapping[str, object]) -> bool:
    role = attributes.get("AXRole")
    if not isinstance(role, str) or role not in PRESSABLE_ROLES:
        return False
    return not _has_name(attributes)


def _has_name(attributes: Mapping[str, object]) -> bool:
    if any(_has_text(attributes.get(name)) for name in _NAMING_ATTRIBUTES):
        return True
    return _has_named_value(attributes.get("AXValue"))


def _has_text(value: object) -> bool:
    return bool(str(value or "").strip())


def _has_named_value(value: object) -> bool:
    if not isinstance(value, str):
        return False

    text = value.strip()
    if not text:
        return False
    return not _is_state_text(text)


def _is_state_text(text: str) -> bool:
    if text.casefold() in _BOOLEAN_STATES:
        return True

    try:
        float(text)
    except ValueError:
        return False
    return True
