from __future__ import annotations

import re

from .actions import ParseError, parse_line
from .executor import DONE
from .live_types import _ActionResult
from .progress.messages import UNVERIFIED
from .repeatedanswer import is_one_question
from .result import STALE
from .revision import STALE_READ, SUPERSEDED
from .session_types import Report
from .taskends import IDLE


_URL_IN_TEXT = re.compile(r"https?://[^\s)\]}>\"']+")
_CATEGORY_ACTION = "action"


# A request that finished longer ago than this is not what "again" means.
REPEAT_MAX_AGE_S = 120.0


def _repeatable_rules() -> dict:
    """data/safety.yaml: repeatable (verbs, tab words, key combos). Read once."""
    from .axtree import safety_rules
    return (safety_rules().get("repeatable") or {})


def _is_repeatable(line: str) -> bool:
    """Whether this line is harmless to run twice anywhere (data/safety.yaml: repeatable)."""
    rules = _repeatable_rules()
    action = parse_line(line)
    if action is None:
        return False
    if action.verb in rules.get("verbs", ()):
        return True
    if action.verb == "tab":
        return action.text in rules.get("tab", ())
    if action.verb == "key":
        return action.text in rules.get("key", ())
    return False


def _last_carried_out(actions: list) -> dict | None:
    """The last entry of a report that was run: a line kept only to say it was not run (planned on
    an earlier read, or for words that are no longer the request) says nothing of how it ended."""
    return next((entry for entry in reversed(actions) if entry.get("detail") not in (STALE_READ, SUPERSEDED)), None)


def is_finished_by_planner(report: Report) -> bool:
    """Whether what planned this report declared it finished, with its failed actions behind it.

    A control pressed with no planner ends its report as finished whether or not it was pressed, and
    the local selector may call a request finished with nothing left to try, so without the cloud
    planner only stale lines after an action that ran are taken as recovered.
    """
    if not report.finished or report.error or report.refused:
        return False

    return report.is_cloud_plan or _has_only_stale_after_done(report.actions)


def is_finish_kept(first: Report, then: Report) -> bool:
    """Whether another local try that did nothing leaves the finish of the one before it standing."""
    if then.is_cloud_plan or then.actions or then.error or then.stopped or then.refused:
        return False

    return is_finished_by_planner(first)


def _has_only_stale_after_done(actions: list[dict]) -> bool:
    statuses = [action["status"] for action in actions]
    while statuses and statuses[-1] == STALE:
        statuses.pop()

    return bool(statuses) and statuses[-1] == DONE


def _action_verb(line: str) -> str:
    """The verb of an action line, or a stable category when it cannot be parsed."""
    try:
        action = parse_line(line or "")
    except ParseError:
        return _CATEGORY_ACTION
    return action.verb if action is not None else _CATEGORY_ACTION


def _first_failed_result(results: list[_ActionResult]) -> _ActionResult | None:
    """The first action result that did not come out done, if any."""
    return next((result for result in results if result.status != DONE), None)


def _failure_summary(result: _ActionResult) -> str:
    """A failed action as its verb and status, without its arguments or detail."""
    return f"{_action_verb(result.line)} -> {result.status}"


def _error_to_tell(report: Report) -> str:
    """The error of a part, none when a question was answered and all that is missing is that a check agrees."""
    is_only_unchecked = report.error == UNVERIFIED or report.error.startswith(IDLE.partition("{")[0])
    if report.answer and is_only_unchecked and is_one_question(report):
        return ""

    return report.error


def _safe_error_message(error: str) -> str:
    """An error safe to show: no quoted payload or web address."""
    from .session import redact_line
    return _URL_IN_TEXT.sub('"…"', redact_line(error or ""))
