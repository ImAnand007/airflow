from __future__ import annotations

from .longtask import Budget, LONG_ROUNDS

FINAL_ROUNDS = 3
CLOSING_HINT = "closing -> {turns} turn(s) remain before the task limit. Prefer finishing or stating what remains."


def closing_hint(budget: Budget, turn: int) -> str | None:
    """Return fixed closing guidance near the configured ceiling, or None when not needed.

    Args:
        budget: Task budget whose configured limits define the ceiling.
        turn: Actual planner turn number for the call.

    Returns:
        The fixed closing hint with the remaining turns, or None outside the final rounds.
    """
    if budget.continuing or not (budget.long or budget.automatic):
        return None

    limits = budget.limits
    configured = int(limits.get("rounds", LONG_ROUNDS))
    limited_by_time = int(budget.longest_s)
    ceiling = max(0, budget.rounds, min(configured, limited_by_time))
    remaining = ceiling - max(1, turn) + 1

    if not 1 <= remaining <= FINAL_ROUNDS:
        return None

    return CLOSING_HINT.format(turns=remaining)
