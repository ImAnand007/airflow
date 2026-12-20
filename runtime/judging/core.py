from __future__ import annotations

import time
from threading import Lock

from ..judge import factory
from ..judge.schema import Evidence, Judge, JudgeError, Question
from ..judge.settings import JudgeSettings, current
from .answer import model_probability

DEFAULT_DONE_TIMEOUT_MS = 2500.0
MINIMUM_DONE_TIMEOUT_MS = 50.0
MILLISECONDS_IN_A_SECOND = 1e3
CONFIGURATION_KEY = "judge"
DONE_TIMEOUT_KEY = "done_timeout_ms"


def done_timeout_in_seconds() -> float:
    """The time the completion check may wait (data/fast.yaml: judge.done_timeout_ms)."""
    from ..fast import config

    block = config().get(CONFIGURATION_KEY)
    value = block.get(DONE_TIMEOUT_KEY, DEFAULT_DONE_TIMEOUT_MS) if isinstance(block, dict) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < MINIMUM_DONE_TIMEOUT_MS:
        value = DEFAULT_DONE_TIMEOUT_MS

    return float(value) / MILLISECONDS_IN_A_SECOND


def build(planner: object, settings: JudgeSettings | None = None) -> Judging | None:
    """This session's judge, built once from the planner, or None when the judge is off."""
    settings = current() if settings is None else settings
    if not settings.enabled:
        return None

    return Judging(factory.build(settings, planner), settings, done_timeout_in_seconds())


class Judging:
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
        self._lock = Lock()

    def probability(self, question: Question, evidence: Evidence, timeout_in_seconds: float) -> float | None:
        """Ask for one probability, or None when the judge fell back or could not answer in time."""
        started = time.perf_counter()
        try:
            answers = self.judge.decide([question], evidence, timeout_in_seconds)
        except JudgeError:
            return None
        finally:
            self._record(time.perf_counter() - started)

        return model_probability(answers, question.name)

    def _record(self, seconds: float) -> None:
        with self._lock:
            self.calls += 1
            self.milliseconds += seconds * MILLISECONDS_IN_A_SECOND
