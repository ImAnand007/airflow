from __future__ import annotations

import time
from collections.abc import Callable
from threading import Lock

from ..judge import factory
from ..judge.chain import FallbackJudge
from ..judge.schema import Evidence, Judge, JudgeError, Question
from ..judge.settings import JudgeSettings, current
from .answer import model_probability

MILLISECONDS_IN_A_SECOND = 1e3


def done_timeout_in_seconds(settings: JudgeSettings) -> float:
    """The time the completion check may wait (data/fast.yaml: judge.done_timeout_ms)."""
    return settings.done_timeout_ms / MILLISECONDS_IN_A_SECOND


def build(planner: object, settings: JudgeSettings | None = None) -> Judging | None:
    """This session's judge, built once from the planner, or None when the judge is off."""
    settings = current() if settings is None else settings
    if not settings.enabled:
        return None

    return Judging(factory.build(settings, planner), settings, done_timeout_in_seconds(settings))


class Judging:
    on_checking: Callable[[bool], None] | None = None

    def __init__(self, judge: Judge, settings: JudgeSettings, done_wait_in_seconds: float) -> None:
        """Keep the session's one judge, its thresholds and what it has cost so far."""
        self.judge = judge
        self.timeout_in_seconds = settings.timeout_ms / MILLISECONDS_IN_A_SECOND
        self.done_timeout_in_seconds = done_wait_in_seconds
        self.done_threshold = settings.done_threshold
        self.early_done_threshold = settings.early_done_threshold
        self.replan_threshold = settings.replan_threshold
        self.calls = 0
        self.milliseconds = 0.0
        self.fallbacks = 0
        self.last_fallback_reason = ""
        self._in_flight = 0
        self._lock = Lock()

    def probability(self, question: Question, evidence: Evidence, timeout_in_seconds: float) -> float | None:
        """Ask for one probability, or None when the judge fell back or could not answer in time."""
        started = time.perf_counter()
        self._begin_request()
        try:
            answers = self.judge.decide([question], evidence, timeout_in_seconds)
        except JudgeError:
            return None
        finally:
            self._record(time.perf_counter() - started)
            self._end_request()

        return model_probability(answers, question.name)

    def _begin_request(self) -> None:
        with self._lock:
            self._in_flight += 1
            is_first_request = self._in_flight == 1
        if is_first_request:
            self._tell_checking(True)

    def _end_request(self) -> None:
        with self._lock:
            self._in_flight -= 1
            is_last_request = self._in_flight == 0
        if is_last_request:
            self._tell_checking(False)

    def _tell_checking(self, is_checking: bool) -> None:
        if self.on_checking is not None:
            self.on_checking(is_checking)

    def _record(self, seconds: float) -> None:
        with self._lock:
            self.calls += 1
            self.milliseconds += seconds * MILLISECONDS_IN_A_SECOND
            if isinstance(self.judge, FallbackJudge):
                self.fallbacks = self.judge.fallbacks
                self.last_fallback_reason = self.judge.last_fallback_reason
