from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..result import STOPPED
from ..snapshot import Snapshot
from ..surface import is_web_document
from ..widget import is_numeric
from . import limits
from .controls import witnessed
from .program import Halted
from .schema import Performed

if TYPE_CHECKING:
    from .perform import Performer

CLOCK = re.compile(r"\d+(?::\d\d)+")       # a player or a timer that ticks is not a screen that is still loading


@dataclass
class Sight:
    performer: Performer
    steps: list[Performed] = field(default_factory=list)
    screen: Snapshot = field(default_factory=lambda: Snapshot({}))
    before: Snapshot | None = None                   # the screen the last step ran on, None when it sent nothing
    has_moved: bool = False                          # whether the screen changed since the last step
    moved_at: float = float("-inf")                  # when a read last differed from the one before it

    @property
    def front(self) -> str:
        """The bundle id of the app in front."""
        return str((self.screen.app or {}).get("bundle_id") or "")

    @property
    def is_moving(self) -> bool:
        """Whether the screen changed a moment ago."""
        return self.performer.clock() - self.moved_at < limits.STILL_AFTER_SECONDS

    def look(self) -> bool:
        """Read the screen as the effect of the last step, and say whether it differs from the read before."""
        self.stop_if_asked()
        last, self.screen = self.screen, self.performer.look()
        is_other = bool(last.app) and motion(last) != motion(self.screen)
        if is_other:
            self.has_moved, self.moved_at = True, self.performer.clock()
        if self.before is not None:
            self.steps[-1] = witnessed(self.steps[-1], self.before, self.screen)

        return is_other

    def look_again(self) -> bool:
        """Read the screen once more after a moment, and say whether it changed."""
        self.performer.pump(limits.POLL_SECONDS)

        return self.look()

    def settle(self) -> None:
        """Read until the screen moved away from what the last step ran on and held still."""
        started = self.performer.clock()
        is_other = self.look()
        while (is_other or not self.has_moved) and self.performer.clock() - started < limits.SETTLE_SECONDS:
            is_other = self.look_again()

    def has_waited(self, started: float, patience: limits.Patience) -> bool:
        """Whether a wait took as long as it may, which is longer while the screen keeps changing."""
        return self.performer.clock() - started >= (patience.moving if self.is_moving else patience.still)

    def stop_if_asked(self) -> None:
        """End the line when the user asked for it.

        Raises:
            Halted: A stop was asked for.
        """
        if self.performer.stopped():
            raise Halted("stopped", STOPPED)


def motion(screen: Snapshot) -> int:
    """Identify a screen by what changes while an app works, and not by what ticks or slides on its own."""
    shown = (element for element in screen.elements
             if element.kind != "menu" and not element.offscreen and not element.seen)
    controls = tuple((element.kind, _still(element.label), element.enabled, element.selected, element.focused,
                      "" if element.secure or is_numeric(element.kind) else _still(element.value)) for element in shown)
    app = screen.app or {}

    return hash((app.get("bundle_id"), app.get("pid"), _still(screen.window), screen.dialog, controls,
                 tuple(map(_still, screen.texts))))


def is_whole(screen: Snapshot) -> bool:
    """Whether a read shows all there is: one cut short, or of a window or a page still empty, does not."""
    parts = [screen.stats, *(screen.stats.get(part) or {} for part in ("window", "menu"))]
    if any(part.get("error") or part.get("truncated") for part in parts):
        return False

    is_page = is_web_document(screen)
    return any(element.in_web if is_page else element.kind != "menu" for element in screen.elements)


def _still(text: str) -> str:
    return CLOCK.sub("", text) if ":" in text else text
