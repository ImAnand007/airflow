from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import TYPE_CHECKING

from ..progress.tracker import STUCK, UNVERIFIED
from .outcomes import ALLOWED_MODELS, CATEGORIES, Outcome

if TYPE_CHECKING:
    from ..progress.tracker import Progress
    from ..session_types import Report


@dataclass(frozen=True)
class ResearchResult:
    report: Report
    proved: bool
    exhausted_public_invalid_planner: bool


def _attributed_outcome(report: Report, success: bool) -> Outcome | None:
    if report.refused or report.stopped or not report.brain_calls or not report.executed:
        return None

    last = report.brain_calls[-1]
    model, category = last["model"], last.get("route")
    if category not in CATEGORIES or model not in ALLOWED_MODELS:
        return None

    duration = 0.0
    cost: float | None = 0.0
    for call in reversed(report.brain_calls):
        if call["model"] != model or call.get("route") != category:
            break

        duration += call["ms_total"]
        charge = call["cost_usd"]
        cost = None if cost is None or charge is None else cost + charge

    if not isfinite(duration) or duration < 0 or cost is not None and (not isfinite(cost) or cost < 0):
        return None

    return Outcome(category, model, success, round(duration), cost)


def verified_outcome(progress: Progress) -> Outcome | None:
    """Attribute only observed results to the final uninterrupted routing phase."""
    report = progress.report
    if not progress.reached and report.error not in (STUCK, UNVERIFIED):
        return None

    return _attributed_outcome(report, progress.reached and not report.error)


def research_outcome(result: ResearchResult) -> Outcome | None:
    """Attribute only an exact note proof or exhausted public invalid-planner rejections."""
    report = result.report
    if result.proved and report.finished and not report.error:
        return _attributed_outcome(report, True)

    if result.exhausted_public_invalid_planner and report.error and not report.finished:
        return _attributed_outcome(report, False)

    return None
