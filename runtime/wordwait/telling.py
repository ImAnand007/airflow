from __future__ import annotations

from ..actions import Action
from ..quoting import quote_field
from .enums import Ending, Mode
from .limits import MOST_CHARACTERS_TOLD, MOST_TEXTS_TOLD
from .trap import Outcome

NOT_RUN = "{line}   -> not run"
CAME = {
    Mode.WORDS: "came: {texts}",
    Mode.GONE: "went: {texts}",
    Mode.ENABLED: "can be used now: {texts}",
}
ALREADY = {
    Mode.WORDS: "not waited for: the screen already said {texts}. Name words that only the new text will have",
    Mode.GONE: "not waited for: no text on the screen has those words",
    Mode.ENABLED: "not waited for: it can already be used: {texts}",
}
UNMET = {
    Ending.NEWS: "it has not come, but this did: {texts}",
    Ending.NEVER: "it has not come in {seconds:g} s; what says it may have other words, or be in another section",
    Ending.LOST: "it has not come, and another window or page is in front",
}
WENT = "it has not come, but other texts went"
GO_ON = "To go on with it and the lines under it, reply only wait"


def told(action: Action, outcome: Outcome, seconds: float) -> str:
    """The line of the history that says how a wait for words ended."""
    texts = ", ".join(f'"{quote_field(text[:MOST_CHARACTERS_TOLD])}"' for text in outcome.texts[:MOST_TEXTS_TOLD])

    return f"{action.line()}   -> {_how(outcome, Mode(action.text or ''), bool(texts)).format(texts=texts, seconds=seconds)}"


def _how(outcome: Outcome, mode: Mode, has_texts: bool) -> str:
    if outcome.ending is Ending.CAME:
        return CAME[mode]
    if outcome.ending is Ending.ALREADY:
        return ALREADY[mode]

    return f"{UNMET[outcome.ending] if has_texts or outcome.ending is not Ending.NEWS else WENT}. {GO_ON}"
