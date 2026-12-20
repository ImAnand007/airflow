from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from threading import Lock

from .schema import Answer, Evidence, Judge, JudgeError, Question

Clock = Callable[[], float]
LATE_REASON = "the judge model answered after the time limit"


class FallbackJudge:
    def __init__(self, primary: Judge, fallback: Judge, clock: Clock = time.monotonic) -> None:
        self.primary = primary
        self.fallback = fallback
        self.clock = clock
        self.name = primary.name
        self.fallbacks = 0
        self.last_fallback_reason = ""
        self._lock = Lock()

    def decide(self, questions: Sequence[Question], evidence: Evidence,
               timeout_in_seconds: float) -> list[Answer]:
        """Ask the primary within the timeout and the fallback when it fails or runs late.

        Counts each fallback and keeps its reason, so a judge that never reaches the model
        is visible in the session report.

        Raises:
            JudgeError: When both the primary and the fallback cannot answer.
        """
        started = self.clock()
        answers, reason = self._ask_primary(questions, evidence, timeout_in_seconds)
        if answers is not None and self._is_in_time(started, timeout_in_seconds):
            return answers

        self._remember(reason or LATE_REASON)

        return self._ask_fallback(questions, evidence, timeout_in_seconds)

    def _ask_primary(self, questions: Sequence[Question], evidence: Evidence,
                     timeout_in_seconds: float) -> tuple[list[Answer] | None, str]:
        try:
            return self.primary.decide(questions, evidence, timeout_in_seconds), ""
        except JudgeError as error:
            return None, str(error)

    def _is_in_time(self, started: float, timeout_in_seconds: float) -> bool:
        return self.clock() - started <= timeout_in_seconds

    def _remember(self, reason: str) -> None:
        with self._lock:
            self.fallbacks += 1
            self.last_fallback_reason = reason

    def _ask_fallback(self, questions: Sequence[Question], evidence: Evidence,
                      timeout_in_seconds: float) -> list[Answer]:
        started = self.clock()
        answers = self.fallback.decide(questions, evidence, timeout_in_seconds)
        latency_ms = round((self.clock() - started) * 1e3, 1)

        return [replace(answer, backend=self.fallback.name, latency_ms=latency_ms) for answer in answers]
