from __future__ import annotations

from typing import TYPE_CHECKING

from .. import preferences
from ..actiontiming import extract_verb
from ..lang import warning_words
from ..live_results import _last_carried_out
from ..result import FAILED
from . import policy
from .gate import GUIDE_MODE

if TYPE_CHECKING:
    from ..live import LiveCommand, LiveReport

GUIDING_KEY = "guiding"


def undone_reason(live: LiveCommand, report: LiveReport, code: str) -> str:
    """Why a request was not done when the saved guide mode kept a rule from doing it, nothing when a planner took over.

    A question asked while acting is guided for that one request only, so the saved mode is not the reason there.

    Args:
        live: The command, which knows what was answered.
        report: What was tried, with how each line came out.
        code: Language the person is told things in.
    """
    if preferences.mode() != GUIDE_MODE or report.cloud_calls or live.answers:
        return ""

    last = _last_carried_out(report.actions)
    if last is None or last["status"] != FAILED or extract_verb(last["line"]) in policy.showing_verbs():
        return ""

    return warning_words(code, GUIDING_KEY)
