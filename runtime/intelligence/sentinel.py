from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace

from .. import watchadvice
from ..actions import Action
from ..errors import BrainError, Interrupted, OverBudget
from .request import Request

WAIT = "wait"
MOST_WAITS_WITH_NO_REPLY = 1     # with nothing new on the screen, a guard that said nothing is asked again next time


def _first(lines: Iterator[Action]) -> Action | None:
    """The first line of the fast model, none when it could not give one."""
    try:
        return next(lines, None)
    except (Interrupted, OverBudget):
        raise
    except BrainError:
        return None


class Guard:
    def __init__(self) -> None:
        """Keep the turns of a watch that bring no news with the fast model for as long as it only goes on waiting."""
        self._turns_with_no_reply = 0

    def plan(self, request: Request, attempt: Callable[[Request], Iterator[Action]], *,
             has_a_choice: bool) -> Iterator[Action]:
        """Plan a turn; one on watch that brings no news goes to the fast model first.

        A long watch then costs little, and what the fast model would do is worked out again by the one of the task.
        One turn with no reply of the fast model only waits on, and the next one in a row goes to the one of the task.

        Args:
            request: The turn.
            attempt: How it is sent to the model that the routing picks for it.
            has_a_choice: Whether the person left the model to the routing.
        """
        if has_a_choice and watchadvice.is_quiet(request.notes):
            lines = attempt(request)
            first = self._counted(_first(lines))
            if first is not None and first.verb == WAIT:
                yield first
                yield from lines
                return

            lines.close()
            request = replace(request, notes=watchadvice.as_news(request.notes))

        self._turns_with_no_reply = 0
        yield from attempt(request)

    def _counted(self, first: Action | None) -> Action | None:
        self._turns_with_no_reply = 0 if first is not None else self._turns_with_no_reply + 1
        if first is not None or self._turns_with_no_reply > MOST_WAITS_WITH_NO_REPLY:
            return first

        return Action(WAIT)
