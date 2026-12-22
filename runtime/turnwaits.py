from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from .actions import Action
from .progress.messages import CHANGES_SCREEN
from .routing import activity_like

ENOUGH_TURNS = 2                     # one may be a page that loads; a second one is another side that answers


@dataclass
class TurnWaits:
    turns_lost: int = 0                          # replies with nothing but a wait, right after a move
    has_moved: bool = False                      # whether the reply before ended in a move, waited for or not
    is_activity: bool = False                    # whether the request names a game or another open-ended activity

    @classmethod
    def for_request(cls, transcript: str, lang: str) -> TurnWaits:
        """The waits of a request that has not taken a turn yet."""
        return cls(is_activity=activity_like(transcript, lang))

    def awaits_others(self, is_long: bool) -> bool:
        """Whether a wait after a move is for somebody else's answer, not for what the move did."""
        return is_long or self.is_activity or self.turns_lost >= ENOUGH_TURNS

    def lines(self, plan: Iterator[Action], takes_turns: bool) -> Iterator[Action]:
        """The lines of a reply, and a wait after a move once the planner keeps spending turns only on waiting.

        Args:
            plan: The lines of the planner.
            takes_turns: Whether this is a long activity, the only one where another side may answer each move.
        """
        has_moved, self.has_moved = self.has_moved, False
        action = next(plan, None)
        if has_moved and (action is None or _awaits_the_screen(action)):
            self.turns_lost += 1

        ends_in_move = False
        while action is not None:
            ends_in_move = action.verb in CHANGES_SCREEN
            self.has_moved = ends_in_move or (self.has_moved and _awaits_the_screen(action))
            yield action
            action = next(plan, None)
        if takes_turns and ends_in_move and self.turns_lost >= ENOUGH_TURNS:
            yield Action("wait")


def _awaits_the_screen(action: Action) -> bool:
    """Whether a line waits for something to change, and not for the seconds or the point it names."""
    return action.verb == "wait" and action.seconds is None and not action.is_trap
