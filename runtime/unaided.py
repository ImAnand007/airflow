from __future__ import annotations

from typing import TYPE_CHECKING

from . import lang
from .result import DRY

if TYPE_CHECKING:
    from .live import LiveCommand

ALONE_WARNING_KEY = "rules_only"
WITH_PLANNER_WARNING_KEY = "rules_and_planner"
NEEDS_A_MODEL_KEY = "needs_a_model"
DRY_RUN_KEY = "needs_a_model_dry_run"


def is_rules_only(brain: object) -> bool:
    """Whether no model on this Mac decides what the rules leave."""
    return getattr(brain, "is_rules_only", False) is True


def start_warning(brain: object, code: str, has_planner: bool) -> str:
    """What a start without the local selector lacks and what still works; nothing when it is there."""
    return start_words(code, has_planner) if is_rules_only(brain) else ""


def start_words(code: str, has_planner: bool) -> str:
    """The sentence for a Mac without the local selector: what is missing and what still works."""
    return lang.warning_words(code, WITH_PLANNER_WARNING_KEY if has_planner else ALONE_WARNING_KEY)


def undone_reason(live: LiveCommand, code: str) -> str:
    """Why a request the rules left ended with nothing done, when nobody could be asked about it."""
    brain = getattr(live.session, "brain", None)
    if live.cloud is not None or not is_rules_only(brain) or not live.brain_reports or live.answers:
        return ""
    last = live.brain_reports[-1]
    if not live._nothing_done(last) or any(action["status"] == DRY for action in last.actions):
        return ""

    return lang.warning_words(code, DRY_RUN_KEY if live.ex.dry_run else NEEDS_A_MODEL_KEY)
