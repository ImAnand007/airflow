from __future__ import annotations

from collections.abc import Sequence

from benchmark.learning.schema import Comparison, Measure
from runtime.world.limits import STEP

HEADER = (f"{'condition':<16}{'task':<12}| {'without':<8}{'turns':>5}{'steps':>7}{'time':>8} "
          f"| {'learned':<8}{'turns':>5}{'steps':>7}{'time':>8}{'naming':>8} | {'saved':>7}")


def worsened(comparison: Comparison) -> str:
    """How learning made a task worse, "" when it did not.

    A control that is no longer there is waited for before the planner takes over, so the first time
    after a change may cost that one wait.
    """
    without, learned = comparison.without, comparison.learned
    allowed = STEP.still if comparison.condition.may_miss else 0.0
    if without.is_done and not learned.is_done:
        return "not done"
    if learned.planner_turns > without.planner_turns:
        return "more planner turns"
    if learned.seconds > without.seconds + allowed:
        return "slower"

    return ""


def table(comparisons: Sequence[Comparison]) -> str:
    """One line for each task in each condition."""
    return "\n".join([HEADER, *map(_row, comparisons)])


def summary(comparisons: Sequence[Comparison]) -> str:
    """What learning saved in all, and every task it made worse."""
    turns = sum(one.without.planner_turns - one.learned.planner_turns for one in comparisons)
    seconds = sum(one.saved_seconds for one in comparisons)
    worse = [f"WORSE with learning: {one.task}, {one.condition.name}: {reason}"
             for one in comparisons if (reason := worsened(one))]

    return "\n".join([f"Learning saved {turns} planner turns and {seconds:.1f} s of simulated time "
                      f"in {len(comparisons)} runs.", *(worse or ["No task got worse with learning."])])


def _row(one: Comparison) -> str:
    return (f"{one.condition.name:<16}{one.task:<12}| {_cells(one.without)} | {_cells(one.learned)}"
            f"{one.learned.naming_turns:>8} | {one.saved_seconds:>5.2f} s {worsened(one)}").rstrip()


def _cells(measure: Measure) -> str:
    return (f"{'done' if measure.is_done else 'FAILED':<8}{measure.planner_turns:>5}{measure.steps:>7}"
            f"{measure.seconds:>6.2f} s")
