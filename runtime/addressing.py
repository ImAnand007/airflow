from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .fast import READY, Step, config
from .judge import questions
from .judge.local import LocalJudge
from .judge.schema import Answer, Evidence, Judge, JudgeError, Question
from .judge.settings import DEFAULT_ADDRESSED_THRESHOLD

if TYPE_CHECKING:
    from .intelligence.connection import Connection

# The judge needs about half a second to a second and a half to answer one question (data/fast.yaml).
DEFAULT_TIMEOUT_IN_SECONDS = 1.5
DEFAULT_MODE = "hold"
ALWAYS_MODE = "always"
NOT_ADDRESSED = "not addressed"
NO_JUDGE = "no judge"
JUDGE_FAILED = "the judge failed"
NO_ANSWER = "the judge gave no answer"
NO_PROBABILITY = "the judge gave no probability"
LOCAL_ANSWER = "the local judge answered"
NO_JUDGE_WARNING_KEY = "no_judge"
UNATTRIBUTED_IGNORE = "ignore"
UNATTRIBUTED_ACT = "act"
DEFAULT_UNATTRIBUTED = UNATTRIBUTED_IGNORE
# The reasons that mean no model attributed this sentence: there was no judge, a local-only judge
# answered, the judge failed, or it gave no answer or no probability.
UNATTRIBUTED_REASONS = frozenset({NO_JUDGE, JUDGE_FAILED, NO_ANSWER, NO_PROBABILITY, LOCAL_ANSWER})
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


def unattributed_action() -> str:
    """data/fast.yaml: what to do with a sentence no judge could attribute (ignore unless act)."""
    chosen = (config().get("listening") or {}).get("unattributed")

    return UNATTRIBUTED_ACT if chosen == UNATTRIBUTED_ACT else DEFAULT_UNATTRIBUTED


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

    def judged(self, transcript: str, recent: deque[str], limits: Limits) -> tuple[bool, str]:
        """Keep context within the account and consent generation that heard it."""
        with self._connection.lock:
            selected = self._selection()
            if selected != self._selected:
                self._connection.invalidate()
                self._selected = selected
            if self._generation != self._connection._generation:
                recent.clear()
                self._generation = self._connection._generation
            addressed, reason = _ask(self, transcript, " ".join(recent), limits)
            if transcript.strip():
                recent.append(" ".join(transcript.split()))
            return addressed, reason

    def is_model_backed(self) -> bool:
        """Whether the planner the connection authorized now answers with a model."""
        with self._connection.lock:
            self._connection.refresh()
            cloud = self._connection.live.cloud

            return _is_model_judge(self._factory(cloud.brain if cloud is not None else None))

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

    def ignores(self, transcript: str, steps: Sequence[Step], matched_rule: bool) -> bool:
        """In always listening, whether this utterance is ignored because it is not addressed.

        A rule that matched never waits for the judge, and the reason is kept in the decision log.
        """
        if self.mode != ALWAYS_MODE or matched_rule:
            return False
        if any(step.status == READY for step in steps):
            return False
        addressed, reason = self._judged(transcript)
        if addressed or self._acts_on_unattributed(reason):
            return False
        self._log(f"  ignored  {reason}")
        self._decide({"ignored": NOT_ADDRESSED, "reason": reason, "mode": self.mode,
                      "time": round(time.time(), 3)})
        return True

    def _acts_on_unattributed(self, reason: str) -> bool:
        """Whether a sentence no judge could attribute is acted on (data/fast.yaml: listening)."""
        return reason in UNATTRIBUTED_REASONS and unattributed_action() == UNATTRIBUTED_ACT

    def is_addressed(self, transcript: str) -> bool:
        """Whether a model answered that the utterance is spoken to the agent.

        The utterances heard just before are given as context, and this one becomes context for
        the next.
        """
        return self._judged(transcript)[0]

    def no_judge_warning(self, code: str) -> str:
        """The warning that always listening has no model judge, or "" when it is not needed.

        Args:
            code: The language code whose pack holds the warning text.
        """
        if self.mode != ALWAYS_MODE or _is_model_judge(self._judge):
            return ""
        if unattributed_action() != UNATTRIBUTED_IGNORE:
            return ""

        return _no_judge_words(code)

    def _judged(self, transcript: str) -> tuple[bool, str]:
        """Whether the utterance is addressed, and why not when it is not."""
        if isinstance(self._judge, ConnectedJudge):
            return self._judge.judged(transcript, self._recent, self._limits)

        addressed, reason = _ask(self._judge, transcript, " ".join(self._recent), self._limits)
        if transcript.strip():
            self._recent.append(" ".join(transcript.split()))
        return addressed, reason


def _ask(judge: Judge | None, transcript: str, context: str, limits: Limits) -> tuple[bool, str]:
    """Whether a model answered that this sentence is addressed to the agent."""
    if judge is None:
        return False, NO_JUDGE
    if not transcript.strip():
        return True, ""

    evidence = Evidence(text=f"{context}\n{transcript}" if context else transcript)
    try:
        answers = judge.decide([questions.addressed()], evidence, limits.timeout_in_seconds)
    except JudgeError:
        return False, JUDGE_FAILED
    return _above(answers, limits.threshold)


def _above(answers: list[Answer], threshold: float) -> tuple[bool, str]:
    if not answers:
        return False, NO_ANSWER

    answer = answers[0]
    if answer.probability is None:
        return False, NO_PROBABILITY
    if answer.backend == LocalJudge.name:
        return False, LOCAL_ANSWER
    if answer.probability < threshold:
        return False, NOT_ADDRESSED
    return True, ""


def _is_model_judge(judge: Judge | None) -> bool:
    """Whether this judge can answer with a model rather than only from the local fallback."""
    if judge is None or isinstance(judge, LocalJudge):
        return False

    probe = getattr(judge, "is_model_backed", None)
    return bool(probe()) if callable(probe) else True


def _no_judge_words(code: str) -> str:
    """The warning text of the language pack, or the English text when the pack has none."""
    words = _warnings(code).get(NO_JUDGE_WARNING_KEY)
    if words:
        return str(words)

    return str(_warnings("en").get(NO_JUDGE_WARNING_KEY, ""))


def _warnings(code: str) -> dict:
    from . import lang
    try:
        return lang.document(code).get("warnings") or {}
    except (KeyError, ValueError):
        return {}


def _drop_note(note: dict) -> None:
    return None


def _silent(message: str) -> None:
    return None
