from __future__ import annotations

from .closingbudget import closing_hint
from .longtask import Budget
from .session_types import Report
from .taskprogress import prompt_line


def planner_notes(budget: Budget, report: Report | None, turn: int) -> list[str]:
    """Return bounded optional hints for a long or multi-step planner turn.

    Args:
        budget: Task budget whose ceiling the closing hint reads.
        report: Task report whose executor receipts feed the progress line, or None when
            receipts must be withheld after a private turn.
        turn: Actual planner turn number for this call.

    Returns:
        At most one progress line and one closing hint, in that order.
    """
    notes: list[str] = []

    progress = prompt_line(report) if report is not None else ""
    if progress:
        notes.append(progress)

    closing = closing_hint(budget, turn)
    if closing:
        notes.append(closing)

    return notes
