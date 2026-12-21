from __future__ import annotations

from typing import TYPE_CHECKING

from .intelligence.catalog import FAST, THINKING

if TYPE_CHECKING:
    from .planner import Call
    from .session_types import Report

TIER_NAMES = frozenset({FAST, THINKING})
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
