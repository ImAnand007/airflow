from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from .executor import DONE, DRY, REFUSED, STOPPED, Result

TOLD_TO_STOP = "told to stop"
HALTED = "the command was halted"
REFUSED_RUN = "a run was refused"
FAILED_RUN = "a run did not happen"
RAN_LONGEST = "it ran for the longest a repetition may"
DRY_RUN = "a dry run runs it once"
# How often a pause between two runs looks at whether it was told to stop.
STOP_CHECK_IN_SECONDS = 0.05


@dataclass(frozen=True)
class Pacing:
    interval_in_seconds: float
    longest_in_seconds: float
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep


@dataclass(frozen=True)
class Repetition:
    first: Result
    last: Result
    runs: int
    ended_by: str


def pacing_from(section: dict) -> Pacing:
    """data/fast.yaml: repeat (interval_s, longest_s)."""
    return Pacing(float(section.get("interval_s", 0.6)), float(section.get("longest_s", 300.0)))


def repeat_until_told(run_once: Callable[[], Result], why_end: Callable[[], str], pacing: Pacing) -> Repetition:
    """Run one action again and again, a pause between two runs, until it has to end.

    Args:
        run_once: Runs the action once, through the executor and its gate.
        why_end: Why the repetition has to end now (told to stop, the command halted), or "".
        pacing: The pause between two runs and the longest the whole may last.

    Returns:
        The first run, the last one, how many there were and why they ended.
    """
    deadline = pacing.clock() + pacing.longest_in_seconds
    first = last = run_once()
    runs = 1
    while True:
        ended_by = _why_the_run_ends(last) or why_end() or _pause(why_end, pacing, deadline)
        if ended_by:
            return Repetition(first, last, runs, ended_by)

        last = run_once()
        runs += 1


def _why_the_run_ends(last: Result) -> str:
    """Why the run that just happened ends the repetition, or ""."""
    if last.status == REFUSED:
        return REFUSED_RUN
    if last.status == STOPPED:
        return TOLD_TO_STOP
    if last.status == DRY:
        return DRY_RUN
    return "" if last.ok else FAILED_RUN


def _pause(why_end: Callable[[], str], pacing: Pacing, deadline: float) -> str:
    """Wait the pause between two runs. Why the repetition ends instead, or "" to run again."""
    wake_at = pacing.clock() + pacing.interval_in_seconds
    while (now := pacing.clock()) < wake_at:
        ended_by = why_end()
        if ended_by:
            return ended_by

        pacing.sleep(min(STOP_CHECK_IN_SECONDS, wake_at - now))

    if pacing.clock() >= deadline:
        return RAN_LONGEST

    return why_end()


def summary_status(repetition: Repetition) -> str:
    """The status the report gives to the runs after the first: how the repetition ended."""
    if repetition.ended_by in (TOLD_TO_STOP, HALTED):
        return STOPPED
    if repetition.ended_by == RAN_LONGEST:
        return DONE
    return repetition.last.status
