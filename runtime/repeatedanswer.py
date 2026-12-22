from __future__ import annotations

import re
from collections.abc import Callable
from typing import TYPE_CHECKING

from . import puthere
from .actions import Action
from .closing import asks_to_be_told
from .judging.completion import SUCCESS_STATUSES
from .lang import document, fold

if TYPE_CHECKING:
    from .session_types import Report

FEWEST_TIMES = 2                             # that a planner gives an answer for it to have nothing else to say
WORDS_BEFORE_A_QUESTION = 1                  # "a qué hora", "hey what's the time"
PAUSES = ",;:.!?"

_WORD = re.compile(r"[\w']+")


def finishes(report: Report, history: list[str], declare_done: Callable[[], bool]) -> bool:
    """Whether a request ended well with an answer that was repeated and never followed by a done.

    Args:
        report: The request so far.
        history: The lines the planner is shown, with every answer it gave.
        declare_done: Checks a done as if the planner had written it, and says whether it was sent back.
    """
    answer = report.answer
    is_repeated = bool(answer) and history.count(Action("answer", text=answer).line()) >= FEWEST_TIMES
    if not is_repeated or not _has_nothing_left(report):
        return False

    is_unchecked = report.is_answer_unchecked
    if declare_done():
        report.tell(answer, is_unchecked=is_unchecked)

    return report.finished


def _has_nothing_left(report: Report) -> bool:
    """Whether every line ran and the last thing that was asked for is to be told something."""
    if any(action.get("status") not in SUCCESS_STATUSES for action in report.actions):
        return False
    if puthere.asks_to_put_somewhere(report) and not puthere.wrote_something(report):
        return False

    last_part = _after_the_last_join(report.transcript, report.lang)
    return asks_to_be_told(last_part, report.lang) or _opens_with_a_question(last_part, report.lang)


def _after_the_last_join(transcript: str, lang: str) -> str:
    """The words after the last joining word or pause, where the last instruction of a request may be."""
    joins = {fold(str(phrase)) for phrase in document(lang)["fast"]["conjunctions"]}
    words = transcript.split()
    starts = [place for place in range(1, len(words))
              if words[place - 1][-1] in PAUSES or fold(words[place - 1]) in joins]

    return " ".join(words[max(starts, default=0):])


def _opens_with_a_question(text: str, lang: str) -> bool:
    """Whether a text starts as a question. An accent tells a question word of Spanish from a joining one."""
    words = _WORD.findall(text.casefold().replace("’", "'"))
    openings = [str(phrase).split() for phrase in document(lang).get("question_openings") or ()]

    return any(words[start:start + len(opening)] == opening
               for opening in openings for start in range(WORDS_BEFORE_A_QUESTION + 1))
