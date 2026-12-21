from __future__ import annotations

from collections.abc import Sequence

from .actions import Action
from .longtask import MAX_REPEATS, RECENT_ACTIONS

REPEATED = "{line}   -> the same command shortcut ran {n} times in a row on a screen that kept changing"
REPEATED_MARK = "   -> the same command shortcut ran"
COMMAND_MODIFIERS = frozenset(("cmd", "command", "ctrl", "control"))


def _parts(text: str | None) -> list[str]:
    return [part for part in (text or "").lower().replace(" ", "").split("+") if part]


def skips_loop_check(verb: str, text: str | None) -> bool:
    """Whether repeating this line is how it works: scrolling, or a key with no command modifier."""
    if verb == "scroll":
        return True

    return verb == "key" and not any(part in COMMAND_MODIFIERS for part in _parts(text))


def _repeats(ran: Sequence[tuple[str | int, int]], line: str | int) -> int:
    return next((count for count, (step, _) in enumerate(reversed(ran)) if step != line), len(ran))


def is_looping(ran: Sequence[tuple[str | int, int]], line: str | int, screen: int,
               action: Action | None = None, history: list[str] | None = None,
               goal: object | None = None) -> bool:
    """Whether a planner about to write this line again is going round in circles.

    It ran it three times of its last ten steps on a screen that said the same as this one, or,
    with no named goal to measure progress against, it ran the same command shortcut three times
    in a row while the screen kept changing: the planner is told once and the next repeat ends it.
    """
    if ran[-RECENT_ACTIONS:].count((line, screen)) >= MAX_REPEATS:
        return True
    if goal is not None or history is None or action is None or action.verb != "key":
        return False

    shown = action.line()
    repeats = _repeats(ran, line)
    if repeats < MAX_REPEATS:
        return False
    if any(entry.startswith(shown + REPEATED_MARK) for entry in history):
        return True

    history.append(REPEATED.format(line=shown, n=repeats))

    return False
