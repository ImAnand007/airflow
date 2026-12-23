from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterable
from typing import Protocol

from . import apps, contextanswer, lang, pointwords, transcriptmask
from .answerrequest import AnswerRequest
from .fast import Router

A_WORD = "airflow"     # means nothing in any language, so every rule is asked and none answers
THREAD_NAME = "airflow-warm-command"

Step = Callable[[], object]


class CommandRules(Protocol):
    def commands(self, code: str) -> object: ...


def steps_for(router: CommandRules, language: str) -> list[Step]:
    """What the first command would load on its way: the installed apps, the rules of the chosen language, or of the
    default ones when it is detected, and the reader of the words at a point. A command that comes meanwhile competes
    with these steps, so what it needs first goes first and other languages load when they are spoken.

    Nothing here acts, listens, looks at the screen or remembers anything."""
    codes = lang.fallbacks() if language == "auto" else (language,)
    languages = [lambda code=code: _ask_every_rule(router, code) for code in codes]

    return [apps.index, *languages, pointwords.warm]


def start(steps: Iterable[Step]) -> threading.Thread:
    """Take the steps one after another on a thread of their own, so a start does not wait for them."""
    thread = threading.Thread(target=_take, args=(tuple(steps),), name=THREAD_NAME, daemon=True)
    thread.start()

    return thread


def _take(steps: tuple[Step, ...]) -> None:
    for step in steps:
        try:
            step()
        except Exception:  # noqa: BLE001  the command that needs it loads it, and says what is wrong
            logging.getLogger(__name__).debug("A warm-up step failed", exc_info=True)


def _ask_every_rule(router: CommandRules, code: str) -> None:
    """Ask the rules a word in one language, on a router of its own: the one that listens keeps what it was told."""
    transcriptmask.mask_transcript(A_WORD, code, is_secure_input=False)
    AnswerRequest(A_WORD, code).needs_planner()
    contextanswer.matches_request(A_WORD, code)
    router.commands(code)
    Router().parse(A_WORD, code)
