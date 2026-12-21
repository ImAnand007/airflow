from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .fast import READY, Step
from .judge import questions
from .judge.schema import Answer, Evidence, Judge, JudgeError, Question
from .judge.settings import DEFAULT_ADDRESSED_THRESHOLD

if TYPE_CHECKING:
    from .intelligence.connection import Connection

DEFAULT_TIMEOUT_IN_SECONDS = 0.4
DEFAULT_MODE = "hold"
ALWAYS_MODE = "always"
NOT_ADDRESSED = "not addressed"
RECENT_UTTERANCES = 3
MILLISECONDS_IN_A_SECOND = 1e3


@dataclass(frozen=True)
class Limits:
    threshold: float = DEFAULT_ADDRESSED_THRESHOLD
    timeout_in_seconds: float = DEFAULT_TIMEOUT_IN_SECONDS


def limits() -> Limits:
    """The addressing limits: the judge settings of data/fast.yaml, parsed in one place."""
    from .judge.settings import current

    settings = current()
    return Limits(settings.addressed_threshold, settings.timeout_ms / MILLISECONDS_IN_A_SECOND)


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


class ConnectedJudge:
    name = "connected"

    def __init__(self, connection: Connection, factory: Callable[[object | None], Judge | None],
                 selection: Callable[[], tuple[bool, str]]) -> None:
        self._connection = connection
        self._factory = factory
        self._selection = selection
        with connection.lock:
            connection.invalidate()
            self._generation = connection._generation
            self._selected = selection()

    def is_addressed(self, transcript: str, recent: deque[str], limits: Limits) -> bool:
        """Keep context within the account and consent generation that heard it."""
        with self._connection.lock:
            selected = self._selection()
            if selected != self._selected:
                self._connection.invalidate()
                self._selected = selected
            if self._generation != self._connection._generation:
                recent.clear()
                self._generation = self._connection._generation
            addressed = _ask(self, transcript, " ".join(recent), limits)
            if transcript.strip():
                recent.append(" ".join(transcript.split()))
            return addressed

    def decide(self, questions: Sequence[Question], evidence: Evidence, timeout_in_seconds: float) -> list[Answer]:
        """Resolve and ask only the planner currently authorized by the connection."""
        with self._connection.lock:
            self._connection.refresh()
            cloud = self._connection.live.cloud
            judge = self._factory(cloud.brain if cloud is not None else None)
            if judge is None:
                return []
            return judge.decide(questions, evidence, timeout_in_seconds)


def _selected_account() -> tuple[bool, str]:
    from . import cloud

    return cloud.allowed(), cloud.planner_name()


def connected_judge(connection: Connection, factory: Callable[[object | None], Judge | None] = build,
                    selection: Callable[[], tuple[bool, str]] = _selected_account) -> Judge:
    """Bind addressing to the current authorized planner."""
    return ConnectedJudge(connection, factory, selection)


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
        if isinstance(self._judge, ConnectedJudge):
            return self._judge.is_addressed(transcript, self._recent, self._limits)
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
