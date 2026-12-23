from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from .actions import Action
from .result import FAILED, STALE, Result

GAP_IN_SECONDS = 0.03       # between two of the same key: an app that is given them all at once drops some


class Reader(Protocol):
    def pump(self, seconds: float) -> None: ...


def run_times(reader: Reader, action: Action, act: Callable[[], Result]) -> Result:
    """Do a line as many times as it says, each with its own checks, up to the first that is stopped or does not go.

    Args:
        reader: Lets the app, and a person who takes over, be heard between two of them.
        action: The line, with how many times it is done.
        act: Does it once.

    Returns:
        The result of the last one, telling how many ran when not all did. One that some of them were sent for
        is never stale, which means that nothing was sent and the line may be sent again.
    """
    result = act()
    for ran in range(1, action.times):
        if not result.ok:
            return _cut_short(result, ran - 1, action.times)

        reader.pump(GAP_IN_SECONDS)
        result = act()

    return result if result.ok or action.times == 1 else _cut_short(result, action.times - 1, action.times)


def _cut_short(result: Result, ran: int, times: int) -> Result:
    status = FAILED if ran and result.status == STALE else result.status
    reason = f": {result.detail}" if result.detail else ""

    return replace(result, status=status, detail=f"it ran {ran} of {times} times{reason}")
