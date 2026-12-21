from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from ..backgroundedit import attribute_text as field_text
from ..effects import Effect, TextState
from .schema import ACCEPTED, Accessibility, Delivery, Ports, stopped_delivery
from .text import read_text_state

DEFAULT_TIMEOUT_IN_SECONDS = 1.0
POLL_INTERVAL_IN_SECONDS = 0.02
STATE_ATTRIBUTES = ("AXValue", "AXSelectedText", "AXEnabled", "AXFocused", "AXExpanded",
                    "AXSelected", "AXTitle", "AXRole", "AXMinValue", "AXMaxValue")
TEXT_STATE_ATTRIBUTES = ("AXValue", "AXSelectedText")
ROLE_ATTRIBUTE = "AXRole"
CHILDREN_ATTRIBUTE = "AXChildren"
FRAME_ATTRIBUTE = "AXFrame"
VERTICAL_SCROLL_BAR = "AXVerticalScrollBar"
POSITION_ATTRIBUTES = ("AXValue", "AXMinValue", "AXMaxValue")
SCROLL_AREA_ROLES = ("AXScrollArea", "AXWebArea")
FRAME_CONTAINER_ROLES = ("AXWindow", "AXScrollArea", "AXWebArea")
SCROLL_MINIMUM = 0.0
SCROLL_MAXIMUM = 1.0
# A page keeps its content below a scroll area or a web area, and a browser window puts the web
# area at depth 8. The walk goes that deep and is bounded in nodes and in time, so a huge tree
# cannot stall a read-back and a page too far down is reported as unreadable instead of guessed.
SCROLL_WALK_DEPTH = 12
SCROLL_WALK_NODES = 400
SCROLL_WALK_SECONDS = 0.08
# The reading before a scroll waits for a tree that was not read yet: nothing has been sent, so it only costs time.
SCROLL_FIRST_WALK_SECONDS = 0.5
PAGE_ELEMENT_LIMIT = 24
TOP_INDEX = 1
EDGE_DIRECTIONS = ("up", "top")


@dataclass(frozen=True)
class Position:
    value: float
    minimum: float | None = None
    maximum: float | None = None


@dataclass(frozen=True)
class Page:
    position: Position | None = None
    tops: tuple[float, ...] = ()

    @property
    def is_readable(self) -> bool:
        """Whether the page's place could be read at all."""
        return self.position is not None or bool(self.tops)


def signature(accessibility: Accessibility, handle: object) -> tuple:
    """The attributes a press has to change for the delivery to be believed."""
    attributes = accessibility.attrs(handle, STATE_ATTRIBUTES) or {}
    for name in TEXT_STATE_ATTRIBUTES:
        whole = field_text(accessibility, handle, name)
        if whole is not None:
            attributes[name] = whole

    return tuple((name, _plain(attributes.get(name))) for name in STATE_ATTRIBUTES)


def window_signature(accessibility: Accessibility, window: object | None) -> tuple:
    """What a window shows when a press opens a sheet or a new view inside it."""
    if window is None:
        return ()

    children = _children(accessibility, window)
    focused = accessibility.attr_raw(window, "AXFocusedUIElement")
    return (len(children) if children is not None else None, focused)


def until(ports: Ports, predicate, timeout_in_seconds: float = DEFAULT_TIMEOUT_IN_SECONDS) -> bool:
    """Wait for `predicate` while the platform delivers notifications, never sleeping blindly."""
    if ports.should_stop():
        return False
    if predicate():
        return True

    deadline = time.monotonic() + timeout_in_seconds
    while time.monotonic() < deadline:
        if ports.should_stop():
            return False
        ports.reader.pump(POLL_INTERVAL_IN_SECONDS)
        if ports.should_stop():
            return False
        if predicate():
            return True

    return not ports.should_stop() and predicate()


@dataclass(frozen=True)
class TextReadBack:
    accessibility: Accessibility
    handle: object
    classify: Callable[[TextState], Effect]

    def current_effect(self) -> Effect:
        """Classify the effect of a text write from one state read."""
        return self.classify(read_text_state(self.accessibility, self.handle))


def deliver_text(ports: Ports, read_back: TextReadBack, via: str) -> Delivery:
    """Wait for a text write to show and return the delivery with its effect read back."""
    if until(ports, lambda: read_back.current_effect() is Effect.VERIFIED):
        return Delivery(via, True, effect=Effect.VERIFIED)
    if ports.should_stop():
        return stopped_delivery(via)
    effect = read_back.current_effect()
    if effect is Effect.VERIFIED:
        return Delivery(via, True, effect=Effect.VERIFIED)

    if effect is Effect.PARTIAL:
        return Delivery(via, False, "partial text insertion", is_final=True, effect=effect)
    return Delivery(via, True, ACCEPTED, is_final=True, effect=effect)


def holds_text(accessibility: Accessibility, handle: object) -> bool:
    """Whether the control reports a text value it can take a new one into."""
    try:
        return field_text(accessibility, handle) is not None
    except Exception:  # A value read that fails is not text a write can trust.
        return False


def selection_covers_whole(accessibility: Accessibility, handle: object) -> bool:
    """Whether the selection is the field's entire value, an empty field counting as covered."""
    try:
        value = field_text(accessibility, handle)
        if value is None:
            return False
        selected = field_text(accessibility, handle, "AXSelectedText")
    except Exception:  # A control whose text cannot be read is not proved to be selected whole.
        return False

    return selected is not None and selected == value


def page_position(accessibility: Accessibility, window: object | None,
                  walk_in_seconds: float = SCROLL_WALK_SECONDS) -> Page | None:
    """Where the window's page sits: its scroll bar value, else the tops of the elements in it.

    The bar is the only reading that also says where the ends of the page are. Without one the
    tops of several elements inside the page are read, and a scroll is believed when any of them
    moves. A page neither reading can reach comes back unreadable, never guessed.
    """
    if window is None:
        return None

    tops: list[float] = []
    for node, role, inside_page in _walk(accessibility, window, walk_in_seconds):
        if role in SCROLL_AREA_ROLES:
            position = _node_position(accessibility, node)
            if position is not None:
                return Page(position=position)
        if not inside_page or role in FRAME_CONTAINER_ROLES:
            continue
        top = _frame_top(accessibility, node)
        if top is not None and len(tops) < PAGE_ELEMENT_LIMIT:
            tops.append(top)

    return Page(tops=tuple(sorted(tops)))


def page_moved(before: Page | None, after: Page | None) -> bool:
    """Whether the page's place changed between two readings, by the bar or by any element."""
    if before is None or after is None:
        return False
    if before.position is not None and after.position is not None:
        return before.position.value != after.position.value
    if before.tops and after.tops:
        return before.tops != after.tops

    return False


def at_edge(position: Position, direction: str) -> bool:
    """Whether the page cannot scroll any further in this direction."""
    if direction in EDGE_DIRECTIONS:
        return position.minimum is not None and position.value <= position.minimum

    return position.maximum is not None and position.value >= position.maximum


def _node_position(accessibility: Accessibility, node: object) -> Position | None:
    bar = accessibility.attr_raw(node, VERTICAL_SCROLL_BAR)
    if bar is None:
        return None

    return _bar_position(accessibility, bar)


def _bar_position(accessibility: Accessibility, bar: object) -> Position | None:
    attributes = accessibility.attrs(bar, POSITION_ATTRIBUTES) or {}
    value = _number(attributes.get("AXValue"))
    if value is None:
        return None

    minimum = _number(attributes.get("AXMinValue"))
    maximum = _number(attributes.get("AXMaxValue"))
    if minimum is None or maximum is None or maximum <= minimum:
        # Some apps report no range, or an empty one: the bar then runs over its usual range.
        return Position(value, SCROLL_MINIMUM, SCROLL_MAXIMUM)

    return Position(value, minimum, maximum)


def _frame_top(accessibility: Accessibility, node: object) -> float | None:
    frame = accessibility.attr(node, FRAME_ATTRIBUTE)
    if not isinstance(frame, (list, tuple)) or len(frame) <= TOP_INDEX:
        return None

    return _number(frame[TOP_INDEX])


def _walk(accessibility: Accessibility, root: object,
          walk_in_seconds: float) -> Iterator[tuple[object, object, bool]]:
    """Walk the tree breadth first, saying for each node whether it sits inside the page."""
    deadline = time.monotonic() + walk_in_seconds
    frontier = [(root, 0, False)]
    seen = 0
    while frontier and seen < SCROLL_WALK_NODES:
        if time.monotonic() > deadline:
            return
        node, depth, inside_page = frontier.pop(0)
        seen += 1
        role = accessibility.attr_raw(node, ROLE_ATTRIBUTE)
        is_page = inside_page or role in SCROLL_AREA_ROLES
        yield node, role, is_page
        if depth >= SCROLL_WALK_DEPTH:
            continue
        frontier.extend((child, depth + 1, is_page) for child in _children(accessibility, node) or ())


def _children(accessibility: Accessibility, node: object) -> list | None:
    """The children of a node as a list: a host answers with its own array type, not a Python list."""
    children = accessibility.attr_raw(node, CHILDREN_ATTRIBUTE)
    if children is None or isinstance(children, (str, bytes)):
        return None
    try:
        return list(children)
    except TypeError:
        return None


def _plain(value: object) -> object:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    return str(value)


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None

    return float(value)
