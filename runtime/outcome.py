from __future__ import annotations

import time
from collections.abc import Sequence
from concurrent.futures import Future
from threading import Thread
from typing import TYPE_CHECKING

from .fast import BRAIN, READY, Step
from .judge import settings as judge_settings
from .judge.questions import outcome
from .judge.schema import Evidence
from .judging.core import Judging
from .session import Report

if TYPE_CHECKING:
    from .live import LiveCommand

OUTCOME_ROUTE = "outcome"
OUTCOME_MARGIN_IN_SECONDS = 1.0
RESULT_FORMAT = "{line}   -> {status}"


def begin(live: LiveCommand, steps: Sequence[Step], text: str) -> None:
    """Start, off this thread, asking whether a request that opened results wants an outcome."""
    live._outcome = _start(live, steps, text)


def continue_as_task(live: LiveCommand, text: str, lang: str) -> None:
    """Let the rule lines finish, then continue as a cloud task when the judge wanted an outcome."""
    live._drain()
    asked = getattr(live, "_outcome", None)
    if asked is None or live.ex.stop.is_set() or live.halted:
        return

    report = Report(lang=lang, transcript=text)
    if not _wanted(live, asked):
        _record(live, False, report)
        return
    if live._settle() or live.ex.stop.is_set():
        _record(live, True, report)
        return

    _record(live, True, _run_task(live, text, lang))


def _start(live: LiveCommand, steps: Sequence[Step], text: str) -> Future[float | None] | None:
    if not _opens_results(steps):
        return None
    if live.cloud is None or live.ex.dry_run or live._private_front():
        return None
    judging = _judging(live)
    if judging is None:
        return None

    return _ask(judging, text)


def _opens_results(steps: Sequence[Step]) -> bool:
    """Whether the rules resolved the whole request into one line that opens a page of results."""
    if len(steps) != 1:
        return False

    step = steps[0]

    return step.intent == "search" and step.status == READY and (step.line or "").startswith('open_url "')


def _judging(live: LiveCommand) -> Judging | None:
    """The cloud planner's judge, or None when the planner or the judge cannot answer."""
    desk = getattr(getattr(live, "cloud", None), "judging", None)
    resolver = getattr(desk, "judge", None)

    return resolver() if callable(resolver) else desk


def _ask(judging: Judging, request_text: str) -> Future[float | None]:
    asked: Future[float | None] = Future()

    def answer() -> None:
        try:
            probability = judging.probability(outcome(), Evidence(text=request_text), judging.timeout_in_seconds)
        except Exception:  # noqa: BLE001  the judge is advisory: its failure is a no, never a broken command
            probability = None
        asked.set_result(probability)

    Thread(target=answer, name="outcome", daemon=True).start()

    return asked


def _wanted(live: LiveCommand, asked: Future[float | None]) -> bool:
    judging = _judging(live)
    if judging is None:
        return False
    try:
        probability = asked.result(timeout=judging.timeout_in_seconds + OUTCOME_MARGIN_IN_SECONDS)
    except TimeoutError:
        return False

    return probability is not None and probability >= judge_settings.current().outcome_threshold


def _run_task(live: LiveCommand, text: str, lang: str) -> Report:
    """The opened results as the start of a cloud task, with what already ran in its history."""
    history = [RESULT_FORMAT.format(line=line, status=status) for line, status, *_ in live.results]
    t0 = live.t_ref if live.t_ref is not None else time.perf_counter()
    step = Step(0, "task", BRAIN, None, text)
    local = Report(lang=lang, transcript=text)
    report = live._escalate(step, local, lang, t0, history, (), None, learn=False)
    live.brain_reports.append(report)

    return report


def _record(live: LiveCommand, wanted: bool, report: Report) -> None:
    live._note({"outcome": wanted, "intent": "search", "words": len(report.transcript.split())},
               OUTCOME_ROUTE, report)
