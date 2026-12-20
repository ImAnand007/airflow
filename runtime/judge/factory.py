from __future__ import annotations

import time
from typing import TYPE_CHECKING

from .chain import FallbackJudge
from .client import chat_completer
from .local import LocalJudge
from .schema import Judge
from .settings import JudgeSettings
from .structured import StructuredJudge

if TYPE_CHECKING:
    from ..planner import ChatBrain


def build(settings: JudgeSettings, planner: object | None) -> Judge:
    """Build the judge for this planner, with the local judge as its fallback.

    A chat planner that sees content is asked with its own endpoint; anything else, including a
    private planner and a disabled judge, stays entirely local.
    """
    fallback = LocalJudge()
    if not settings.enabled:
        return fallback

    primary = _model_judge(settings, planner)
    if primary is None:
        return fallback

    return FallbackJudge(primary=primary, fallback=fallback, clock=time.monotonic)


def _model_judge(settings: JudgeSettings, planner: object | None) -> StructuredJudge | None:
    brain = _chat_brain(planner)
    if brain is None or not brain.sees_content:
        return None

    model = settings.model or brain.model
    complete = chat_completer(brain.base_url, brain.api_key, model, brain.http)

    return StructuredJudge(complete=complete, name=brain.provider)


def _chat_brain(planner: object | None) -> "ChatBrain | None":
    from ..planner import ChatBrain

    return planner if isinstance(planner, ChatBrain) else None
