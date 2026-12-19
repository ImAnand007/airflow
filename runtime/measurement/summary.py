from __future__ import annotations

from typing import TYPE_CHECKING

from ..metrics import Event

if TYPE_CHECKING:
    from ..live import LiveReport


def command(report: LiveReport, route: str, stopped: bool) -> Event:
    """Measure actual executions, never infer whether the requested goal was achieved."""
    ran = [action for action in report.actions if action["status"] == "done"]
    timed = [action for action in ran if action.get("source") != "memory"]
    first = report.ms_first_action
    last = report.ms_done
    if timed and first is None:
        first = min(action["t"] for action in timed)
        last = max(action["t_done"] for action in timed)

    return Event(
        kind="command",
        provider="cloud" if report.cloud_calls else route,
        actions=len(ran),
        first_ms=max(0.0, first) if first is not None else None,
        duration_ms=max(0.0, last) if last is not None else None,
        outcome=_outcome(report, stopped),
    )


def _outcome(report: LiveReport, stopped: bool) -> str:
    statuses = {action["status"] for action in report.actions}
    if report.refused or "refused" in statuses:
        return "cancelled"
    if stopped or "stopped" in statuses:
        return "interrupted"
    if report.error or statuses.intersection({"failed", "stale"}):
        return "error"
    return "ok"
