from __future__ import annotations

import re
from collections.abc import Callable
from typing import TYPE_CHECKING

from . import puthere
from .actions import Action
from .actiontiming import extract_verb
from .closing import asks_to_be_told
from .judging.completion import NOT_DONE, SELECT_FIRST, SUCCESS_STATUSES
from .lang import document, fold

if TYPE_CHECKING:
    from .session_types import Report

FEWEST_TIMES = 2                             # that a planner gives an answer for it to have nothing else to say
WORDS_BEFORE_A_QUESTION = 1                  # "a qué hora", "hey what's the time"
PAUSES = ",;:.!?"
ANSWER = "answer"
SENT_BACK = frozenset((NOT_DONE, SELECT_FIRST))

_WORD = re.compile(r"[\w']+")


class AnswersSinceTheLastAction:
    def __init__(self) -> None:
        self.is_repeated = False             # the round itself ended by giving an earlier answer again
        self.is_sent_back = False            # the check of a done asked for another look, and no answer came since
        self._told: list[str] = []
        self._lines_read = 0

    def read_round(self, history: list[str], ran_an_action: bool) -> None:
        """Read the lines that one more round left. An answer from before an action counts no more."""
        lines = history[self._lines_read:]
        self._lines_read = len(history)
        if ran_an_action:
            self._told = []

        self.is_repeated = bool(lines) and lines[-1] in self._told
        self._told += [line for line in lines if extract_verb(line) == ANSWER or line in SENT_BACK]
        self.is_sent_back = bool(self._told) and self._told[-1] in SENT_BACK


def finishes(report: Report, history: list[str], declare_done: Callable[[], bool]) -> bool:
    """Whether a request ended well with an answer that was repeated and never followed by a done.

    Args:
        report: The request so far.
        history: The lines the planner is shown, with every answer it gave.
        declare_done: Checks a done as if the planner had written it, and says whether it was sent back.
    """
    answer = report.answer
    is_repeated = bool(answer) and history.count(Action(ANSWER, text=answer).line()) >= FEWEST_TIMES
    if not is_repeated or not _has_nothing_left(report):
        return False

    is_unchecked = report.is_answer_unchecked
    if declare_done():
        report.tell(answer, is_unchecked=is_unchecked)
    if not report.finished:
        report.error = ""                    # the planner declared nothing: an answer the check refuses is no failure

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
