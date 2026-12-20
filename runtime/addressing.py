from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from .fast import READY, Step
from .judge import questions
from .judge.schema import Answer, Evidence, Judge, JudgeError

DEFAULT_ADDRESSED_THRESHOLD = 0.5
DEFAULT_TIMEOUT_IN_SECONDS = 0.4
DEFAULT_MODE = "hold"
ALWAYS_MODE = "always"
NOT_ADDRESSED = "not addressed"
RECENT_UTTERANCES = 3


@dataclass(frozen=True)
class Limits:
    threshold: float = DEFAULT_ADDRESSED_THRESHOLD
    timeout_in_seconds: float = DEFAULT_TIMEOUT_IN_SECONDS


def limits() -> Limits:
    """The addressing limits: `judge.addressed_threshold` of data/fast.yaml and the judge timeout."""
    from .fast import config
    from .judge.settings import current

    block = config().get("judge") or {}
    return Limits(_threshold(block.get("addressed_threshold")), current().timeout_ms / 1e3)


def _threshold(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return DEFAULT_ADDRESSED_THRESHOLD
    return min(1.0, max(0.0, float(value)))


def build(planner: object | None) -> Judge | None:
    """A judge for a planner that sees content, or None when no model judge is available."""
    if not getattr(planner, "sees_content", False):
        return None

    from .judge.factory import build as build_judge
    from .judge.settings import current

    settings = current()
    if not settings.enabled:
        return None
    return build_judge(settings, planner)


class Addressing:
    def __init__(self, decide: Callable[[dict], None] | None = None,
                 log: Callable[[str], None] | None = None) -> None:
        self.mode = DEFAULT_MODE
        self._judge: Judge | None = None
        self._limits = Limits()
        self._decide = decide or _drop_note
        self._log = log or _silent
        self._recent: deque[str] = deque(maxlen=RECENT_UTTERANCES)

    def set_judge(self, judge: Judge | None, limits: Limits | None = None) -> None:
        """Use this judge for the next utterances; None means there is nothing to ask."""
        self._judge = judge
        self._limits = limits or self._limits

    def enabled(self) -> bool:
        """Whether there is a judge to ask."""
        return self._judge is not None

    def ignores(self, transcript: str, steps: Sequence[Step], matched_rule: bool) -> bool:
        """In always listening, whether this utterance is ignored because it is not addressed.

        A rule that matched never waits for the judge, and the reason is kept in the decision log.
        """
        if self.mode != ALWAYS_MODE or not self.enabled() or matched_rule:
            return False
        if any(step.status == READY for step in steps):
            return False
        if self.is_addressed(transcript):
            return False
        self._log(f"  ignored  {NOT_ADDRESSED}")
        self._decide({"ignored": NOT_ADDRESSED, "mode": self.mode, "time": round(time.time(), 3)})
        return True

    def is_addressed(self, transcript: str) -> bool:
        """Whether the utterance is spoken to the agent; True when there is no judge.

        The utterances heard just before are given as context, and this one becomes context for
        the next.
        """
        addressed = _ask(self._judge, transcript, " ".join(self._recent), self._limits)
        if transcript.strip():
            self._recent.append(" ".join(transcript.split()))
        return addressed


def _ask(judge: Judge | None, transcript: str, context: str, limits: Limits) -> bool:
    if judge is None or not transcript.strip():
        return True

    evidence = Evidence(text=f"{context}\n{transcript}" if context else transcript)
    try:
        answers = judge.decide([questions.addressed()], evidence, limits.timeout_in_seconds)
    except JudgeError:
        return True
    return _above(answers, limits.threshold)


def _above(answers: list[Answer], threshold: float) -> bool:
    if not answers:
        return True

    probability = answers[0].probability
    if probability is None:
        return True
    return probability >= threshold


def _drop_note(note: dict) -> None:
    return None


def _silent(message: str) -> None:
    return None
