from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass

from .schema import Accessibility, Ports

DEFAULT_TIMEOUT_IN_SECONDS = 1.0
POLL_INTERVAL_IN_SECONDS = 0.02
STATE_ATTRIBUTES = ("AXValue", "AXSelectedText", "AXEnabled", "AXFocused", "AXExpanded",
                    "AXSelected", "AXTitle", "AXRole", "AXMinValue", "AXMaxValue")
SCROLL_AREA_ROLES = ("AXScrollArea", "AXWebArea")
FRAME_CONTAINER_ROLES = ("AXWindow", "AXScrollArea", "AXWebArea")
VERTICAL_SCROLL_BAR = "AXVerticalScrollBar"
POSITION_ATTRIBUTES = ("AXValue", "AXMinValue", "AXMaxValue")
SCROLL_MINIMUM = 0.0
SCROLL_MAXIMUM = 1.0
SCROLL_WALK_DEPTH = 4
SCROLL_WALK_LIMIT = 40


@dataclass(frozen=True)
class Position:
    value: float
    minimum: float | None = None
    maximum: float | None = None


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


def scroll_position(accessibility: Accessibility, window: object | None) -> Position | None:
    """Where the target window's content sits, from its scroll bar or a visible element."""
    if window is None:
        return None

    bar = _vertical_scroll_bar(accessibility, window)
    if bar is not None:
        return _bar_position(accessibility, bar)

    return _frame_position(accessibility, window)


def moved(before: Position | None, after: Position | None) -> bool:
    """Whether the page's position changed between two readings."""
    return before is not None and after is not None and before != after


def at_edge(position: Position, direction: str) -> bool:
    """Whether the page cannot scroll any further in this direction."""
    if direction in ("up", "top"):
        return position.minimum is not None and position.value <= position.minimum

    return position.maximum is not None and position.value >= position.maximum


def _vertical_scroll_bar(accessibility: Accessibility, window: object) -> object | None:
    for node in _walk(accessibility, window):
        bar = accessibility.attr_raw(node, VERTICAL_SCROLL_BAR)
        if bar is not None and accessibility.attr_raw(node, "AXRole") in SCROLL_AREA_ROLES:
            return bar

    return None


def _bar_position(accessibility: Accessibility, bar: object) -> Position | None:
    attributes = accessibility.attrs(bar, POSITION_ATTRIBUTES) or {}
    value = _number(attributes.get("AXValue"))
    if value is None:
        return None

    minimum = _number(attributes.get("AXMinValue"))
    maximum = _number(attributes.get("AXMaxValue"))
    return Position(value, SCROLL_MINIMUM if minimum is None else minimum,
                    SCROLL_MAXIMUM if maximum is None else maximum)


def _frame_position(accessibility: Accessibility, window: object) -> Position | None:
    for node in _walk(accessibility, window):
        if node is window or accessibility.attr_raw(node, "AXRole") in FRAME_CONTAINER_ROLES:
            continue
        frame = accessibility.attr_raw(node, "AXFrame")
        if isinstance(frame, (list, tuple)) and len(frame) >= 2 and _number(frame[1]) is not None:
            return Position(float(frame[1]))

    return None


def _walk(accessibility: Accessibility, root: object) -> Iterator[object]:
    frontier = [(root, 0)]
    seen = 0
    while frontier and seen < SCROLL_WALK_LIMIT:
        node, depth = frontier.pop(0)
        seen += 1
        yield node
        if depth >= SCROLL_WALK_DEPTH:
            continue
        children = accessibility.attr_raw(node, "AXChildren")
        if isinstance(children, (list, tuple)):
            frontier.extend((child, depth + 1) for child in children)


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None

    return float(value)

