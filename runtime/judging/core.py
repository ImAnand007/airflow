from __future__ import annotations

import time
from collections.abc import Callable
from threading import Lock

from ..judge import factory
from ..judge.chain import FallbackJudge
from ..judge.schema import Answer, Evidence, Judge, JudgeError, Question
from ..judge.settings import JudgeSettings, current
from .answer import model_answer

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


class Counters:
    def __init__(self) -> None:
        """Keep what the judge has cost, shared by every judge a settings change replaces."""
        self.calls = 0
        self.milliseconds = 0.0
        self.fallbacks = 0
        self.last_fallback_reason = ""
        self.objections = 0
        self.overrules = 0
        self.lock = Lock()


class Judging:
    on_checking: Callable[[bool], None] | None = None

    def __init__(self, judge: Judge, settings: JudgeSettings, done_wait_in_seconds: float) -> None:
        """Keep the session's one judge, its thresholds and what it has cost so far."""
        self.judge = judge
        self.timeout_in_seconds = settings.timeout_ms / MILLISECONDS_IN_A_SECOND
        self.done_timeout_in_seconds = done_wait_in_seconds
        self.done_threshold = settings.done_threshold
        self.not_done_threshold = settings.not_done_threshold
        self.early_done_threshold = settings.early_done_threshold
        self.counters = Counters()
        self._fallbacks_from_earlier_judges = 0
        self._in_flight = 0
        self._lock = Lock()

    @property
    def calls(self) -> int:
        """How many questions the session has put to a judge."""
        return self.counters.calls

    @property
    def milliseconds(self) -> float:
        """What those questions have cost in time."""
        return self.counters.milliseconds

    @property
    def fallbacks(self) -> int:
        """How many questions the model judge could not answer."""
        return self.counters.fallbacks

    @property
    def last_fallback_reason(self) -> str:
        """Why the model judge last fell back to the local answer."""
        return self.counters.last_fallback_reason

    def use_counters(self, counters: Counters) -> None:
        """Report into the counters the session keeps across a settings change."""
        self.counters = counters
        self._fallbacks_from_earlier_judges = counters.fallbacks

    def probability(self, question: Question, evidence: Evidence, timeout_in_seconds: float) -> float | None:
        """Ask for one probability, or None when the judge fell back or could not answer in time."""
        answer = self.answer(question, evidence, timeout_in_seconds)

        return None if answer is None else answer.probability

    def answer(self, question: Question, evidence: Evidence, timeout_in_seconds: float) -> Answer | None:
        """Ask one question of probability, or None when the judge fell back or could not answer in time."""
        started = time.perf_counter()
        self._begin_request()
        try:
            answers = self.judge.decide([question], evidence, timeout_in_seconds)
        except JudgeError:
            return None
        finally:
            self._record(time.perf_counter() - started)
            self._end_request()

        return model_answer(answers, question.name)

    def record_objection(self) -> None:
        """Count a declared done the judge sent back for another look."""
        with self.counters.lock:
            self.counters.objections += 1

    def record_overrule(self) -> None:
        """Count a second declared done accepted after the judge asked for another look."""
        with self.counters.lock:
            self.counters.overrules += 1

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
        with self.counters.lock:
            self.counters.calls += 1
            self.counters.milliseconds += seconds * MILLISECONDS_IN_A_SECOND
            if isinstance(self.judge, FallbackJudge):
                self.counters.fallbacks = self._fallbacks_from_earlier_judges + self.judge.fallbacks
                self.counters.last_fallback_reason = self.judge.last_fallback_reason
