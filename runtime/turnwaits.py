from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass

from .actions import Action
from .longtask import signature
from .progress.messages import CHANGES_SCREEN
from .snapshot import Snapshot


@dataclass
class TurnWaits:
    read_window: Callable[[], Snapshot]
    is_needed: bool = False                      # another side was seen to answer the moves of this task
    has_moved: bool = False                      # whether the reply before ended in a move

    def lines(self, plan: Iterator[Action], told: Snapshot) -> Iterator[Action]:
        """The lines of a reply, without the turns a planner would spend only on waiting for another side.

        Args:
            plan: The lines of the planner.
            told: The screen it was told: an answer that came while it thought is not on it.

        Returns:
            The same lines, with a look in place of a wait for what is already there, and a wait after a move
            once this task showed that another side answers.
        """
        has_moved, self.has_moved = self.has_moved, False
        first = next(plan, None)
        if has_moved and (first is None or first.verb == "wait") and signature(self.read_window()) != signature(told):
            self.is_needed = True
            yield Action("look")
            return

        last = first
        while last is not None:
            self.has_moved = last.verb in CHANGES_SCREEN
            yield last
            last = next(plan, None)
        if self.is_needed and self.has_moved:
            yield Action("wait")
