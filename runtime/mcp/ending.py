from __future__ import annotations

from dataclasses import dataclass

from ..judging.completion import SUCCESS_STATUSES
from ..live_results import _last_carried_out, _safe_error_message
from ..live_types import LiveReport
from ..session_policy import redact_line
from .enums import TaskStatus


@dataclass(frozen=True)
class Ending:
    status: TaskStatus
    text: str = ""


def ending_of(report: LiveReport, is_stopped: bool) -> Ending:
    """How a command ended: a last action that did not happen is a failure unless the planner finished after it."""
    text = report.answer or report.error
    if is_stopped:
        return Ending(TaskStatus.STOPPED, text)

    last = _last_carried_out(report.actions)
    has_failed_action = last is not None and last["status"] not in SUCCESS_STATUSES
    if report.refused or report.error or (has_failed_action and not report.is_finished_by_planner):
        return Ending(TaskStatus.FAILED, text or _describe(last))

    return Ending(TaskStatus.DONE, text)


def _describe(action: dict | None) -> str:
    if action is None:
        return ""

    parts = (action["status"], redact_line(action["line"]), _safe_error_message(action["detail"]))
    return " ".join(part for part in parts if part)
