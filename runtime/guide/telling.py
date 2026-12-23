from __future__ import annotations

from typing import TYPE_CHECKING

from ..actiontiming import extract_verb
from ..lang import warning_words
from ..live_results import _last_carried_out
from ..result import FAILED
from . import policy

if TYPE_CHECKING:
    from ..live import LiveCommand, LiveReport

GUIDING_KEY = "guiding"


def undone_reason(live: LiveCommand, report: LiveReport, code: str) -> str:
    """Why a request was not done when guide mode kept a rule from doing it, nothing when a planner took it over.

    Args:
        live: The command, which knows whether it guides.
        report: What was tried, with how each line came out.
        code: Language the person is told things in.
    """
    if not live.guide.is_active() or report.cloud_calls or live.answers:
        return ""

    last = _last_carried_out(report.actions)
    if last is None or last["status"] != FAILED or extract_verb(last["line"]) in policy.showing_verbs():
        return ""

    return warning_words(code, GUIDING_KEY)
