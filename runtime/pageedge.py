from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from . import target as command_target
from . import targetwindow
from .background import Ports, verify
from .background.schema import Accessibility
from .result import DONE, FAILED, STOPPED
from .scroll import Scroller

EDGE_DIRECTIONS = ("top", "bottom")
PAGE_DIRECTIONS = ("up", "down")
EDGE_KEYS = {"top": "home", "bottom": "end"}
# A page stops changing when it reaches its edge, so the wheel fallback is turned in bounded steps:
# a page still moving after these turns is reported as moved, with the edge left unconfirmed.
EDGE_STEPS = 6
EDGE_LIMIT_IN_SECONDS = 5.0
# The read-back after a key or a wheel turn waits this long for the page to show the movement.
SETTLE_IN_SECONDS = 0.3
STOPPED_WHILE_SCROLLING = "stopped while scrolling"
PAGE_NOT_READ = "the page could not be read"
PAGE_DID_NOT_MOVE = "the page did not move"


class FrontReader(Protocol):
    ax: Accessibility

    def pump(self, seconds: float = 0.05) -> None:
        """Let the platform deliver pending notifications for a moment."""
        ...

    def actual_front(self) -> dict | None:
        """The app the system has in front."""
        ...


class FrontPage:
    def __init__(self, scroller: Scroller, reader: FrontReader, press: Callable[[str], bool],
                 should_stop: Callable[[], bool]) -> None:
        self.scroller = scroller
        self.accessibility = reader.ax
        self.press = press
        self.should_stop = should_stop
        self.window = _window_in_front(reader)
        self.ports = Ports(reader.ax, reader, None, should_stop)


@dataclass(frozen=True)
class Movement:
    is_readable: bool
    is_moved: bool
    is_at_edge: bool = False
    is_stopped: bool = False
    edge: str = ""

    @property
    def status(self) -> str:
        """The status of the result: a stop, a finished move, or a page that did not move."""
        if self.is_stopped:
            return STOPPED
        if not self.is_readable or self.is_moved or self.is_at_edge:
            return DONE

        return FAILED

    @property
    def detail(self) -> str:
        """What the read-back showed, for whoever reads the result."""
        if self.is_stopped:
            return STOPPED_WHILE_SCROLLING
        if not self.is_readable:
            return PAGE_NOT_READ
        if self.edge and self.is_at_edge:
            return f"the page is at its {self.edge}"
        if self.edge and self.is_moved:
            return f"the page moved, but its {self.edge} was not confirmed"
        if not self.is_moved:
            return PAGE_DID_NOT_MOVE

        return ""


def scroll_page(page: FrontPage, direction: str) -> Movement:
    """Move the page in front the way the direction asks, and say what the read-back showed.

    Raises:
        ValueError: The direction is not one a scroll knows.
    """
    if direction in EDGE_DIRECTIONS:
        return to_edge(page, direction)
    if direction in PAGE_DIRECTIONS:
        return by_page(page, direction)

    raise ValueError(f"no scroll for {direction!r}")


def to_edge(page: FrontPage, direction: str) -> Movement:
    """Go to the top or the bottom of the page, with the key first and the wheel as the fallback."""
    if page.should_stop():
        return Movement(is_readable=False, is_moved=False, is_stopped=True, edge=direction)

    before = _read(page, verify.SCROLL_FIRST_WALK_SECONDS)
    if not before.is_readable:
        return _one_wheel_turn(page, direction)

    page.press(EDGE_KEYS[direction])

    after = _settled(page, before)
    if _is_at_edge(after, direction):
        return Movement(is_readable=True, is_moved=verify.page_moved(before, after), is_at_edge=True,
                        edge=direction)

    return _to_the_edge_by_wheel(page, direction, after)


def by_page(page: FrontPage, direction: str) -> Movement:
    """One screenful of the page, and whether the read-back saw it move."""
    before = _read(page, verify.SCROLL_FIRST_WALK_SECONDS)
    if not before.is_readable:
        return _one_wheel_turn(page, direction)

    if _turn(page, direction) is False:
        return Movement(is_readable=True, is_moved=False, is_stopped=True)

    after = _settled(page, before)

    return Movement(is_readable=after.is_readable, is_moved=verify.page_moved(before, after))


def _to_the_edge_by_wheel(page: FrontPage, direction: str, previous: verify.Page) -> Movement:
    """Turn the wheel until the page stops changing, which is its edge, within the limits."""
    deadline = time.monotonic() + EDGE_LIMIT_IN_SECONDS
    moved = False
    for _ in range(EDGE_STEPS):
        if page.should_stop() or time.monotonic() > deadline:
            return Movement(is_readable=previous.is_readable, is_moved=moved,
                            is_stopped=page.should_stop(), edge=direction)
        if _turn(page, direction) is False:
            return Movement(is_readable=previous.is_readable, is_moved=moved, is_stopped=True,
                            edge=direction)

        current = _settled(page, previous)
        if not current.is_readable:
            return Movement(is_readable=False, is_moved=moved, edge=direction)
        if not verify.page_moved(previous, current):
            return Movement(is_readable=True, is_moved=moved, is_at_edge=True, edge=direction)

        moved, previous = True, current

    return Movement(is_readable=previous.is_readable, is_moved=moved, edge=direction)


def _one_wheel_turn(page: FrontPage, direction: str) -> Movement:
    """A page nothing can be read from gets its wheel turn, with the move reported as unread."""
    stopped = _turn(page, direction) is False or page.should_stop()

    return Movement(is_readable=False, is_moved=False, is_stopped=stopped)


def _turn(page: FrontPage, direction: str) -> bool:
    """One turn of the wheel: the whole page towards its edge, or one screenful."""
    if direction in EDGE_DIRECTIONS:
        return page.scroller.edge(direction, should_stop=page.should_stop) is not False

    return page.scroller.page(direction, should_stop=page.should_stop) is not False


def _settled(page: FrontPage, before: verify.Page) -> verify.Page:
    """The page once the just sent movement has stopped showing in the read."""
    moved = lambda: verify.page_moved(before, _read(page))
    verify.until(page.ports, moved, SETTLE_IN_SECONDS)

    return _read(page)


def _read(page: FrontPage, walk_in_seconds: float = verify.SCROLL_WALK_SECONDS) -> verify.Page:
    """Where the window's page sits, the empty page when the host cannot be read for it."""
    found = verify.page_position(page.accessibility, page.window, walk_in_seconds)

    return found if found is not None else verify.Page()


def _is_at_edge(reading: verify.Page, direction: str) -> bool:
    """Whether the read-back says the page cannot go any further in this direction."""
    return reading.position is not None and verify.at_edge(reading.position, direction)


def _window_in_front(reader: FrontReader) -> object | None:
    """The focused window of the app in front, the one a scroll of the page acts on."""
    front = command_target.actual_front(reader) or {}

    return targetwindow.window_of(reader, int(front.get("pid") or 0))[0]
