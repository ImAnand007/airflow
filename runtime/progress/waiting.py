from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Sequence
from functools import cache
from typing import TYPE_CHECKING

from ..lang import available, document, fold
from ..longtask import is_wait
from .messages import CHANGES

if TYPE_CHECKING:
    from ..session_types import Report
    from .tracker import Progress

_WORD = re.compile(r"[\w']+")


def gave_up(progress: Progress) -> bool:
    """Whether done came before any action ran or answer was given, unless a wait was all that was asked."""
    report = progress.report

    return not (report.executed or report.answer or is_over(report, progress.history, progress.observed))


def is_over(report: Report, history: Sequence[str], screens: Collection[int]) -> bool:
    """Whether a request only waits, the planner did wait and more than one screen was seen."""
    has_waited = any(is_wait(line) or line in CHANGES for line in history)

    return has_waited and len(screens) > 1 and only_waits(report.transcript, report.lang)


def only_waits(transcript: str, lang: str) -> bool:
    """Whether every word of a request is known to belong to one wait: "wait until the download finishes".

    A word that the pack does not list may be one more instruction, so with any of them the answer is no.
    """
    wait = _wait_pattern(lang)

    return wait is not None and wait.fullmatch(" ".join(_words(transcript))) is not None


@cache
def _wait_pattern(lang: str) -> re.Pattern[str] | None:
    terms = document(lang).get("only_waits") if lang in available() else None
    if not terms:
        return None

    said = {role: _any_of(phrases) for role, phrases in terms.items()}
    awaited = f"(?:{said['awaited']}|{said['articles']} {said['things']})"
    clause = f"(?:{awaited} {said['endings']}|{said['endings']}(?: {awaited})?)"

    return re.compile(f"(?:{said['courtesy']} )*{said['openings']} {clause}(?: {said['courtesy']})*")


def _any_of(phrases: Iterable[str]) -> str:
    return f"(?:{'|'.join(re.escape(' '.join(_words(phrase))) for phrase in phrases)})"


def _words(text: str) -> list[str]:
    return _WORD.findall(fold(text))
