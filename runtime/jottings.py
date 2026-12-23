from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence

from .actions import Action
from .snapshot import quote_field

REMEMBER = "remember"
MOST_JOTTINGS = 12
MOST_CHARACTERS = 300
LEAD = "What you wrote down in earlier turns of this task, the latest last:"
FEWEST_STEPS = 2          # a request of one or two steps is over before anything is forgotten
HOW = (
    "You see only the screen in front, and of what you saw before only what is written below. When a later step on another "
    'screen needs something this one shows, your first line is remember "which names, states or amounts", in under fifteen '
    "words: remember is an action line that shows nothing to the user and comes back in every later turn. Write only what is "
    "new there, never the request, your plan or what the lines above already tell, and no such line when nothing is. Never "
    "go back to look at what you remember, unless it may have changed.")


class Jottings:
    def __init__(self) -> None:
        """Keep what the planner wants to know later: each turn it is shown only the screen in front."""
        self._kept: list[str] = []

    def lines(self, plan: Iterable[Action]) -> Iterator[Action]:
        """The lines of a reply without those that write something down, which are kept."""
        for action in plan:
            if action.verb == REMEMBER:
                self._keep(action.text or "")
            else:
                yield action

    def notes(self) -> list[str]:
        """What was written down, as one note, or none."""
        return ["\n".join((LEAD, *(f"- {text}" for text in self._kept)))] if self._kept else []

    def _keep(self, text: str) -> None:
        told = quote_field(" ".join(text.split()), MOST_CHARACTERS)
        self._kept = [*(kept for kept in self._kept if kept != told), told][-MOST_JOTTINGS:]


def hint(history: Sequence[str], *, may_wait: bool) -> str:
    """How to write something down, once a request is seen to take several screens or may have to wait."""
    return HOW if may_wait or len(history) > FEWEST_STEPS else ""
