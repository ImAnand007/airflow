from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .actiontiming import is_effective_action
from .files.words import CHANGING_VERBS
from .intelligence.catalog import FAST, THINKING
from .intelligence.pricing import charge, is_cost_unknown
from .progress.messages import CHANGES_SCREEN
from .result import DONE

if TYPE_CHECKING:
    from .actions import Action
    from .planner import Call
    from .result import Result
    from .session_types import Report
    from .snapshot import Element

TIER_NAMES = frozenset({FAST, THINKING})
CHANGES_SOMETHING = CHANGES_SCREEN | CHANGING_VERBS
OMITTED_PICTURE = "omitted"


def tier_of(call: Call) -> str:
    """The tier of a call: its own field, or its route when that route names a tier."""
    tier = getattr(call, "tier", None)
    if isinstance(tier, str) and tier:
        return tier

    route = getattr(call, "route", "")

    return route if route in TIER_NAMES else ""


def planner_fields(call: Call) -> dict[str, object]:
    """The counts and flags a planner call adds to a log row, neutral for a planner without them."""
    return {
        "cached_tokens": getattr(call, "cached_tokens", 0),
        "elements_sent": getattr(call, "elements_sent", 0),
        "elements_dropped": getattr(call, "elements_dropped", 0),
        "picture_omitted": getattr(call, "picture_omitted", False),
        "cut": getattr(call, "cut", False),
        "tier": tier_of(call),
    }


def call_record(call: Call) -> dict[str, object]:
    """Build the report entry for one planner call, carrying no words the user said, saw or typed."""
    return {
        "_id": id(call),
        "provider": call.provider,
        "model": call.model,
        "route": getattr(call, "route", ""),
        "ms_first_line": call.ms_first_line,
        "ms_total": call.ms_total,
        "prompt_tokens": call.prompt_tokens,
        "completion_tokens": call.completion_tokens,
        "cost_usd": call.cost_usd,
        "text": call.text,
        **planner_fields(call),
    }


def record_call(report: Report, call: Call) -> None:
    """Add one planner call to the report, and drop a picture the turn went without."""
    report.brain_calls.append(call_record(call))
    if getattr(call, "picture_omitted", False):
        report.pictures = max(report.pictures - 1, 0)
        report.record_picture_failure(OMITTED_PICTURE)


def cost_so_far(report: Report, call: Call | None) -> float:
    """What the request spent in dollars, with the call in flight that the report does not hold yet."""
    if call is None or (report.brain_calls and report.brain_calls[-1].get("_id") == id(call)):
        return report.cost_usd

    return report.cost_usd + (charge(call) or 0.0)


def count_cloud_call(report: Report, call: Call) -> None:
    """Add one cloud call to the report: the dollars its vendor told, or what its tokens come to."""
    charged = charge(call)
    report.cloud_calls += 1
    report.cost_usd = round(report.cost_usd + (charged or 0.0), 6)
    report.brain_calls[-1].update(charge_usd=charged, is_cost_unknown=is_cost_unknown(call))


def count_earlier_calls(report: Report, calls: Iterable[Call]) -> None:
    """Add what a turn was charged for before the call that answered it, such as a reply that was cut and sent again."""
    for call in calls:
        report.brain_calls.append(call_record(call))
        count_cloud_call(report, call)


@dataclass(frozen=True)
class Ran:
    action: Action
    result: Result
    touched: Element | None      # the control the line named, as it was read before the line ran
    is_drafted: bool
    seconds: float               # from the end of speech to the end of the action


def record_action(report: Report, ran: Ran) -> None:
    """Add one executed line to the report, and the time of the first one that had an effect."""
    result, started_at_ms = ran.result, ran.seconds * 1e3 - ran.result.ms
    report.actions.append({"line": result.action, "status": result.status, "detail": result.detail,
                           "kind": ran.touched.kind if ran.touched is not None else "", "verb": ran.action.verb,
                           "fallback": result.fallback, "risk": result.risk, "ms": result.ms,
                           "label": result.label, "app": result.app, "drafted": ran.is_drafted,
                           "t": round(started_at_ms, 1)})
    if result.status == DONE and ran.action.verb in CHANGES_SOMETHING:
        report.goes_on_after_its_answer()
    if report.ms_to_first_action is None and is_effective_action(result.status, ran.action.verb):
        report.ms_to_first_action = round(started_at_ms, 1)
