from __future__ import annotations

import time

from .schema import Accessibility, Ports

DEFAULT_TIMEOUT_IN_SECONDS = 1.0
POLL_INTERVAL_IN_SECONDS = 0.02
STATE_ATTRIBUTES = ("AXValue", "AXSelectedText", "AXEnabled", "AXFocused", "AXExpanded",
                    "AXSelected", "AXTitle", "AXRole", "AXMinValue", "AXMaxValue")


def signature(accessibility: Accessibility, handle: object) -> tuple:
    """The attributes a press has to change for the delivery to be believed."""
    attributes = accessibility.attrs(handle, STATE_ATTRIBUTES) or {}
    return tuple((name, _plain(attributes.get(name))) for name in STATE_ATTRIBUTES)


def window_signature(accessibility: Accessibility, window: object | None) -> tuple:
    """What a window shows when a press opens a sheet or a new view inside it."""
    if window is None:
        return ()

    children = accessibility.attr_raw(window, "AXChildren")
    focused = accessibility.attr_raw(window, "AXFocusedUIElement")
    return (len(children) if isinstance(children, (list, tuple)) else None, focused)


def until(ports: Ports, predicate, timeout_in_seconds: float = DEFAULT_TIMEOUT_IN_SECONDS) -> bool:
    """Wait for `predicate` while the platform delivers notifications, never sleeping blindly."""
    if predicate():
        return True

    deadline = time.monotonic() + timeout_in_seconds
    while time.monotonic() < deadline:
        if ports.should_stop():
            return False
        ports.reader.pump(POLL_INTERVAL_IN_SECONDS)
        if predicate():
            return True

    return predicate()


def holds_text(accessibility: Accessibility, handle: object) -> bool:
    """Whether the control reports a text value it can take a new one into."""
    return isinstance(accessibility.attr(handle, "AXValue"), str)


def contains_text(accessibility: Accessibility, handle: object, text: str) -> bool:
    """Whether the field's value or its selection now holds the inserted text."""
    value = accessibility.attr(handle, "AXValue")
    if isinstance(value, str) and text in value:
        return True

    selected = accessibility.attr(handle, "AXSelectedText")
    return isinstance(selected, str) and text in selected


def value_is(accessibility: Accessibility, handle: object, text: str) -> bool:
    """Whether the field's whole value became exactly `text`."""
    return accessibility.attr(handle, "AXValue") == text


def selection_covers_whole(accessibility: Accessibility, handle: object) -> bool:
    """Whether the selection is the field's entire value, an empty field counting as covered."""
    value = accessibility.attr(handle, "AXValue")
    if not isinstance(value, str):
        return False

    selected = accessibility.attr(handle, "AXSelectedText")
    return isinstance(selected, str) and selected == value


def _plain(value: object) -> object:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    return str(value)
