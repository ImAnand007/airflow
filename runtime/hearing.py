from __future__ import annotations

from typing import TYPE_CHECKING

from . import lang, negation
from .intent_review import supports_review

if TYPE_CHECKING:
    from transcription.second import SecondOpinion
    from .live import LiveCommand

MINIMUM_NAME_CONFIDENCE = 0.80


def check_destination(live: LiveCommand, second: SecondOpinion, audio: list, text: str,
                      code: str, confidence: float) -> None:
    """Let an independent hearing veto a weak launch, never substitute an action."""
    if confidence >= MINIMUM_NAME_CONFIDENCE or not callable(getattr(second, "compare", None)):
        return
    if not supports_review(getattr(live.session, "brain", None)):
        return

    steps = live.router.parse(text, code, final=True, site=live.site)
    if len(steps) != 1 or steps[0].intent != "open" or steps[0].remembered:
        return

    line = steps[0].line or ""
    if not line.startswith(("open_url ", "open_app ")):
        return

    heard = second.compare(audio, code)
    if not heard:
        return
    alternatives = live.router.parse(heard, code, final=True, site=live.site)
    if len(alternatives) != 1 or alternatives[0].line != line or negation.guard(heard, code).holds:
        live.hearing_question = lang.load(code).fast.get("hearing_question") or lang.load("en").fast["hearing_question"]
