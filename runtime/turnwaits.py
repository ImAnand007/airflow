from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from .actions import Action
from .progress.messages import CHANGES_SCREEN

ENOUGH_TURNS = 2                     # one may be a page that loads; a second one is another side that answers


@dataclass
class TurnWaits:
    turns_lost: int = 0                          # replies with nothing but a wait, right after a move
    has_moved: bool = False                      # whether the reply before ended in a move

    def lines(self, plan: Iterator[Action], takes_turns: bool) -> Iterator[Action]:
        """The lines of a reply, and a wait after a move once the planner keeps spending turns only on waiting.

        Args:
            plan: The lines of the planner.
            takes_turns: Whether this is a long activity, the only one where another side may answer each move.
        """
        has_moved, self.has_moved = self.has_moved, False
        action = next(plan, None)
        if has_moved and (action is None or action.verb == "wait"):
            self.turns_lost += 1

        while action is not None:
            self.has_moved = action.verb in CHANGES_SCREEN
            yield action
            action = next(plan, None)
        if takes_turns and self.has_moved and self.turns_lost >= ENOUGH_TURNS:
            yield Action("wait")
