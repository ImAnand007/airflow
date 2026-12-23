from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace

from ..actions import Action

ONLY_LOOKS = frozenset({"look", "read"})
WAITED_FOR = "a change at {x:g} {y:g} of the picture"


def lines(plan: Iterator[Action], is_quiet: Callable[[], bool]) -> Iterator[Action]:
    """The lines of a reply, where a wait for a place with nothing to do under it is one for anything new on the screen.

    Such a wait would only see its point, and what is awaited may show in another part of a quiet window.

    Args:
        plan: The lines of the planner.
        is_quiet: Whether nothing moves by itself in the window.
    """
    action = next(plan, None)
    while action is not None:
        waits_for_a_place = action.is_trap and action.start is not None
        following = next(plan, None) if waits_for_a_place else None
        does_nothing_then = following is None or following.verb in ONLY_LOOKS
        if waits_for_a_place and does_nothing_then and is_quiet():
            x, y = action.start
            yield replace(action, target=None, start=None, text=WAITED_FOR.format(x=x, y=y))
            return

        yield action
        action = following if waits_for_a_place else next(plan, None)
