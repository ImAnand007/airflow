from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from itertools import product

from ..actions import Action
from ..snapshot import Snapshot
from ..surface import is_web_document
from . import limits
from .controls import CONTENT_KINDS, foreseen_risk, is_shown
from .sight import Sight

SOUGHT_KINDS = CONTENT_KINDS | {"tab"}
SOUGHT_VERBS = frozenset(("press", "open", "menu"))
DIRECTIONS = ("down", "up")

type Turn = Callable[[str], bool]            # moves one page in a direction, False when it cannot


def may_be_out_of_view(step: Action, screen: Snapshot) -> bool:
    """Whether a step names content that a read lacks and that a list may hold further on, with no risk in it."""
    if step.verb not in SOUGHT_VERBS or step.kind not in SOUGHT_KINDS or is_shown(step, screen):
        return False

    return foreseen_risk(step, screen.app) is None


@dataclass
class Search:
    sight: Sight
    step: Action
    lang: str
    pages_left: int = limits.MAX_PAGES_SOUGHT

    def run(self) -> None:
        """Turn the pages of what holds controls like the one of the step, until it shows or there is no more.

        What the pages bring up is not the effect of the last step.
        """
        self.sight.before = None
        for turn, direction in product(self._turns(), DIRECTIONS):
            if self._is_over(turn, direction):
                return

    def _turns(self) -> list[Turn]:
        """How to move each list that holds such controls, else the page: a browser offers no action to move one."""
        screen = self.sight.screen
        peers = [element.handle for element in screen.elements if element.kind == self.step.kind
                 and element.handle is not None and not element.in_web and not element.offscreen]
        areas = self.sight.performer.areas_around(peers)
        if areas:
            return [area.turn for area in areas]

        return [self._turn_page] if is_web_document(screen) else []

    def _turn_page(self, direction: str) -> bool:
        line = Action("scroll", text=direction)

        return self.sight.performer.executor.run(line, self.sight.screen, self.lang).ok

    def _is_over(self, turn: Turn, direction: str) -> bool:
        """Go one way while the screen changes, and say whether the control showed or the app is no longer in front."""
        sight, app = self.sight, self.sight.front
        while self.pages_left:
            sight.stop_if_asked()
            if not turn(direction):
                return False
            self.pages_left -= 1
            sight.has_moved = False
            sight.settle()
            if is_shown(self.step, sight.screen) or sight.front != app:
                return True
            if not sight.has_moved:
                return False

        return True
