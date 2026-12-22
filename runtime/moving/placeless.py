from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace

from ..actions import Action

ONLY_LOOKS = frozenset({"look", "read"})
WAITED_FOR = "a change at {x:g} {y:g} of the picture"


def lines(plan: Iterator[Action], watches_for_news: Callable[[], bool]) -> Iterator[Action]:
    """The lines of a reply, where a wait for a place with nothing to do under it is one for anything new on the screen.

    Such a wait would only see its point, and what is awaited may show in another part of a quiet window.

    Args:
        plan: The lines of the planner.
        watches_for_news: Whether the task may be put on watch, and its window is quiet.
    """
    action = next(plan, None)
    while action is not None:
        following = next(plan, None) if action.is_trap else None
        does_nothing_then = following is None or following.verb in ONLY_LOOKS
        if action.is_trap and does_nothing_then and watches_for_news():
            x, y = action.start
            yield replace(action, target=None, start=None, text=WAITED_FOR.format(x=x, y=y))
            return

        yield action
        action = following if action.is_trap else next(plan, None)
