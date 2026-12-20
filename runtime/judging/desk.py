from __future__ import annotations

from typing import TYPE_CHECKING

from .completion import Completion, should_replan
from .core import Judging, build
from .staleness import Change, asks_for_a_new_plan

if TYPE_CHECKING:
    from ..session_types import Report

UNBUILT = object()


class Desk:
    def __init__(self, planner: object, judging: Judging | None = None) -> None:
        """Hold the planner: the judge is built from it on first use unless one is given."""
        self._planner = planner
        self._judging: object = UNBUILT if judging is None else judging

    def judge(self) -> Judging | None:
        """This session's one judge, or None when the judge is off or has no model."""
        if self._judging is UNBUILT:
            self._judging = build(self._planner)

        return self._judging if isinstance(self._judging, Judging) else None

    def complete(self, completion: Completion) -> bool:
        """Whether a declared done needs another planner turn."""
        return should_replan(completion, self.judge())

    def replan(self, change: Change, is_private: bool) -> bool | None:
        """Whether an unexpected change needs a new plan; None when no judge can answer."""
        return asks_for_a_new_plan(change, self.judge(), is_private)

    def record(self, report: Report) -> None:
        """Keep what the judge cost in the session report, without building an unused one."""
        if isinstance(self._judging, Judging):
            report.judge_calls = self._judging.calls
            report.judge_ms = round(self._judging.milliseconds, 1)
            report.judge_fallbacks = self._judging.fallbacks
