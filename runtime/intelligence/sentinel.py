from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace

from .. import watchadvice
from ..actions import Action
from .request import Request

WAIT = "wait"


def plan(request: Request, attempt: Callable[[Request], Iterator[Action]], *, has_a_choice: bool) -> Iterator[Action]:
    """Plan a turn; one on watch that brings no news goes to the fast model for as long as it only goes on waiting.

    A long watch then costs little, and what the fast model would do is worked out again by the one of the task.

    Args:
        request: The turn.
        attempt: How it is sent to the model that the routing picks for it.
        has_a_choice: Whether the person left the model to the routing.
    """
    if has_a_choice and watchadvice.is_quiet(request.notes):
        lines = attempt(request)
        first = next(lines, None)
        if first is not None and first.verb == WAIT:
            yield first
            yield from lines
            return

        lines.close()
        request = replace(request, notes=watchadvice.as_news(request.notes))

    yield from attempt(request)
