from __future__ import annotations

import math

from benchmark.background.limits import BRING_FORWARD_MARGIN_IN_SECONDS, MAXIMUM_UNREADABLE_SHARE
from benchmark.background.schema import AwayInterval, FocusChange, PointerMove, Verdict

Acceptance = tuple[bool, str]


def accept(verdict: Verdict, needs_front: bool) -> Acceptance:
    """Whether the witness saw what a background task may do.

    Args:
        verdict: What the witness saw during the task.
        needs_front: The task needs one action with its window in front.

    Returns:
        Whether it passes, and why not.
    """
    blind = _blindness(verdict)
    if blind:
        return False, blind

    if needs_front:
        return _accept_one_bring_forward(verdict)

    return _accept_clean(verdict)


def stray_focus_changes(verdict: Verdict, needs_front: bool) -> tuple[FocusChange, ...]:
    """The focus changes nobody may make: all of them, or those outside the one bring-forward."""
    allowed = _the_bring_forward(verdict) if needs_front else None
    return tuple(change for change in verdict.focus_changes if not _is_inside(allowed, change.at_seconds))


def _blindness(verdict: Verdict) -> str:
    readable = verdict.samples_taken - verdict.unreadable_samples
    if readable < 2 or verdict.unreadable_samples > verdict.samples_taken * MAXIMUM_UNREADABLE_SHARE:
        return (f"the witness could not read the front app in {verdict.unreadable_samples} of "
                f"{verdict.samples_taken} samples")
    return ""


def _accept_clean(verdict: Verdict) -> Acceptance:
    if verdict.clean:
        return True, ""

    problems = [_describe_changes(verdict.focus_changes), _describe_moves(verdict.pointer_moves),
                _describe_away(verdict.away_intervals)]
    return False, "; ".join(problem for problem in problems if problem)


def _accept_one_bring_forward(verdict: Verdict) -> Acceptance:
    count = len(verdict.forward_intervals)
    if count != 1:
        return False, f"expected one bring-forward, saw {count}"

    interval = verdict.forward_intervals[0].away
    if not interval.returned:
        return False, "the user's app did not come back to the front after the bring-forward"

    changes = stray_focus_changes(verdict, needs_front=True)
    moves = tuple(move for move in verdict.pointer_moves if not _is_inside(interval, move.at_seconds))
    others = tuple(away for away in verdict.away_intervals if away != interval)
    problems = [_describe_changes(changes), _describe_moves(moves), _describe_away(others)]
    found = "; ".join(problem for problem in problems if problem)
    return (False, found) if found else (True, "")


def _the_bring_forward(verdict: Verdict) -> AwayInterval | None:
    if len(verdict.forward_intervals) != 1:
        return None
    return verdict.forward_intervals[0].away


def _is_inside(interval: AwayInterval | None, at_seconds: float) -> bool:
    return interval is not None and interval.covers(at_seconds, BRING_FORWARD_MARGIN_IN_SECONDS)


def _describe_changes(changes: tuple[FocusChange, ...]) -> str:
    if not changes:
        return ""
    first = changes[0]
    return (f"the focus changed {len(changes)} time(s) (first at {first.at_seconds:.2f} s, {first.kind}: "
            f"{first.before} -> {first.after})")


def _describe_moves(moves: tuple[PointerMove, ...]) -> str:
    if not moves:
        return ""
    first = moves[0]
    return (f"the pointer moved {len(moves)} time(s) (first at {first.at_seconds:.2f} s, by "
            f"{math.dist(first.before, first.after):.0f} points)")


def _describe_away(intervals: tuple[AwayInterval, ...]) -> str:
    if not intervals:
        return ""
    longest = max(interval.seconds for interval in intervals)
    unreturned = sum(1 for interval in intervals if not interval.returned)
    tail = f", {unreturned} time(s) without coming back" if unreturned else ""
    return f"another app held the front {len(intervals)} time(s), longest {longest:.2f} s{tail}"
