"""Scrolling: one screenful, an edge of the page, or an element brought into view.

The agent can only act on what the accessibility tree exposes, and a page or a long list
shows a fraction of it. Three moves cover what people ask for:

    page("down")      just under half the screen, capped on tall displays, so nothing is skipped
    edge("bottom")    as far as the page goes, in one long turn of the wheel
    reveal(ax, el)    scroll the element itself into view through AXScrollToVisible

The wheel is posted in pixel units and in small steps: a single huge delta is clamped (or
dropped) by most apps, so a jump to the bottom would stop half way. Keyboard combos
(Page Down, Home, End) would be simpler but they go to whatever has the focus, which is
often a field the user is typing in. Going to an end of the page in front is decided by
runtime/pageedge.py, which presses Home or End first and reads the page back; `edge()` here
is its wheel fallback, and what a window that is not in front uses.

Everything macOS goes through `events`, an object with `wheel(dy)` (positive scrolls up)
and `screen_height()`. It is built on first use, so importing this module never loads
Quartz: tests pass a fake and no event ever reaches the screen.

The wheel goes out in many small steps, so a movement can also be asked to stop while it
runs: `should_stop` is a callable the caller owns, asked before each step, and the methods
return True when they finished and False when they were stopped part way. The events are
posted through runtime.keys, which tags them, so the takeover watcher can tell a scroll of
ours from one of the user's and does not stop the agent with its own wheel.
"""
from __future__ import annotations

from collections.abc import Callable

from . import keys

# Quartz wheel deltas are pixels; a single delta above this is clamped by most apps.
WHEEL_STEP_PX = 400
# One ordinary screenful: less than half the screen so seeking a section does not skip it.
PAGE_FRACTION = 0.45
# A tall display does not need a longer ordinary stride than this.
MAXIMUM_PAGE_PIXELS = 480.0
# How far "to the bottom" goes: enough for any page we are likely to meet, in one turn.
EDGE_SCREENS = 24
# A positive wheel1 delta moves the view towards the top of the page, so going down is negative.
_SIGN = {"up": 1, "top": 1, "down": -1, "bottom": -1}


def page_distance(screen_height: float, fraction: float | None = None) -> float:
    """The pixels one page down or up moves: the requested fraction, or the capped default."""
    if fraction is not None:
        return max(1.0, screen_height * fraction)

    return max(1.0, min(screen_height * PAGE_FRACTION, MAXIMUM_PAGE_PIXELS))


def edge_distance(screen_height: float) -> float:
    """The pixels one jump to the top or the bottom of the page moves."""
    return screen_height * EDGE_SCREENS


def direction_delta(direction: str, screen_height: float) -> float:
    """The wheel delta in pixels for one direction, positive towards the top of the page."""
    if direction in ("up", "down"):
        return _SIGN[direction] * page_distance(screen_height)
    if direction in ("top", "bottom"):
        return _SIGN[direction] * edge_distance(screen_height)

    raise ValueError(f"no distance for {direction!r}")


class _QuartzEvents:
    """The real thing: one scroll-wheel event in pixel units, and the main screen's height."""

    def wheel(self, dy: float) -> None:
        import Quartz as Q
        ev = Q.CGEventCreateScrollWheelEvent(None, Q.kCGScrollEventUnitPixel, 1, dy)
        Q.CGEventSetFlags(ev, 0)     # with the modifier of the last combo, a turn of the wheel would zoom
        keys._post(ev)

    def screen_height(self) -> float:
        import Quartz as Q
        return float(Q.CGDisplayBounds(Q.CGMainDisplayID()).size.height)


class Scroller:
    def __init__(self, events=None):
        self._events = events

    @property
    def events(self):
        if self._events is None:
            self._events = _QuartzEvents()
        return self._events

    def page(self, direction: str, fraction: float | None = None,
             should_stop: Callable[[], bool] | None = None) -> bool:
        """One capped page down or up in front, or the fraction asked for. False when stopped."""
        if direction not in ("up", "down"):
            raise ValueError(f"page needs up or down, not {direction!r}")
        pixels = page_distance(self.events.screen_height(), fraction)
        return self._wheel(_SIGN[direction] * pixels, should_stop)

    def edge(self, direction: str, should_stop: Callable[[], bool] | None = None) -> bool:
        """To the top or the bottom of the page in front. False when stopped part way."""
        if direction not in ("top", "bottom"):
            raise ValueError(f"edge needs top or bottom, not {direction!r}")
        return self._wheel(_SIGN[direction] * edge_distance(self.events.screen_height()), should_stop)

    def reveal(self, ax, handle, should_stop: Callable[[], bool] | None = None) -> bool:
        """Ask the element to scroll itself into view. True when the app did it.

        There is only one call to make, so a stop is checked once, before it: an element that
        would move the page under the user's hands is not asked at all.
        """
        if should_stop is not None and should_stop():
            return False
        err = ax.AS.AXUIElementPerformAction(handle, "AXScrollToVisible")
        if isinstance(err, tuple):            # pyobjc reports some calls as (error, result)
            err = err[0]
        return err == 0

    def _wheel(self, dy: float, should_stop: Callable[[], bool] | None = None) -> bool:
        """The same movement as a series of small steps, so no app clamps it away.

        A long turn of the wheel is many steps and therefore takes a while, so the stop is
        asked for before each one and the page stops moving where it is. Nothing is held down.
        """
        left = int(round(abs(dy)))
        sign = 1 if dy >= 0 else -1
        while left > 0:
            if should_stop is not None and should_stop():
                return False
            step = min(left, WHEEL_STEP_PX)
            self.events.wheel(sign * step)
            left -= step
        return True