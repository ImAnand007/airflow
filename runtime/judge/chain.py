from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import replace

from .schema import Answer, Evidence, Judge, JudgeError, Question

Clock = Callable[[], float]


class FallbackJudge:
    def __init__(self, primary: Judge, fallback: Judge, clock: Clock = time.monotonic) -> None:
        self.primary = primary
        self.fallback = fallback
        self.clock = clock
        self.name = primary.name

    def decide(self, questions: Sequence[Question], evidence: Evidence,
               timeout_in_seconds: float) -> list[Answer]:
        """Ask the primary within the timeout and the fallback when it fails or runs late.

        Every call keeps its own timing, so the judge carries no shared state between threads.

        Raises:
            JudgeError: When both the primary and the fallback cannot answer.
        """
        started = self.clock()
        answers = self._ask_primary(questions, evidence, timeout_in_seconds)
        if answers is not None and self._is_in_time(started, timeout_in_seconds):
            return answers

        return self._ask_fallback(questions, evidence, timeout_in_seconds)

    def _ask_primary(self, questions: Sequence[Question], evidence: Evidence,
                     timeout_in_seconds: float) -> list[Answer] | None:
        try:
            return self.primary.decide(questions, evidence, timeout_in_seconds)
        except JudgeError:
            return None

    def _is_in_time(self, started: float, timeout_in_seconds: float) -> bool:
        return self.clock() - started <= timeout_in_seconds

    def _ask_fallback(self, questions: Sequence[Question], evidence: Evidence,
                      timeout_in_seconds: float) -> list[Answer]:
        started = self.clock()
        answers = self.fallback.decide(questions, evidence, timeout_in_seconds)
        latency_ms = round((self.clock() - started) * 1e3, 1)

        return [replace(answer, backend=self.fallback.name, latency_ms=latency_ms) for answer in answers]
