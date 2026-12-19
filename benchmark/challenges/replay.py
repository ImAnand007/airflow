from collections.abc import Iterator
from dataclasses import replace

from runtime.actions import TREE_CHANGING, Action, ParseError, parse_line
from runtime.snapshot import Snapshot
from runtime.executor import DONE, FAILED, REFUSED, Result
from runtime.fast import config
from runtime.planner import BrainError
from runtime.safety import StopFlag, classify
from runtime.session import Report, Session

from .schema import Challenge, Policy, Turn


def reference(task: Challenge, cloud: bool) -> tuple[str, ...]:
    """Keep local typing with its submit action until the session requests a new turn."""
    if cloud:
        return task.reference

    turns = []
    pending = []
    for reply in task.reference:
        pending.append(reply)
        action = parse_line(reply.splitlines()[-1])
        if action and action.verb in TREE_CHANGING:
            turns.append("\n".join(pending))
            pending.clear()

    if pending:
        turns.append("\n".join(pending))

    return tuple(turns)


def script(lines: tuple[str, ...]) -> Policy:
    """Deliver one planner turn at a time without inventing a final done."""
    replies = iter(lines)

    def decide(turn: Turn) -> str:
        return next(replies, "")

    return decide


class Planner:
    last = None

    def __init__(self, decide: Policy, cloud: bool) -> None:
        self.cloud = cloud
        self.decide = decide
        self.turns = 0

    def plan(self, language: str, command: str, snapshot: Snapshot, history: list[str]) -> Iterator[Action]:
        """Use the planner branch of Session without a provider, tools or pictures."""
        self.turns += 1
        turn = Turn(language, command, snapshot, tuple(history))
        reply = self.decide(turn)
        if not reply:
            raise BrainError("plan-exhausted")

        try:
            for line in reply.splitlines():
                action = parse_line(line)
                if action is None:
                    raise BrainError("invalid-line")

                yield action

        except ParseError as error:
            raise BrainError("invalid-line") from error


class Hands:
    dry_run = False

    def __init__(self, challenge: Challenge) -> None:
        self.surface = challenge.start()
        self.stop = StopFlag()
        self.decision = challenge.decision
        self.confirmations = 0
        self.public_codes = set(challenge.public_codes)
        self.extra_confirmations = 0
        self.failure = ""

    def run(self, action: Action, snapshot: Snapshot, language: str) -> Result:
        """Check the real classifier before touching only the in-memory surface."""
        line = action.line()
        risk = classify(action, snapshot)
        if risk is not None:
            self.confirmations += 1
            if not self._approve(risk.kind, line):
                return Result(REFUSED, line, risk=risk.kind)

        elif self.decision and line == self.decision.line:
            self.failure = "missing-confirmation"
            return Result(REFUSED, line)

        problem = self.surface.apply(action)
        if problem:
            self.failure = problem
            self.stop.set()
            return Result(FAILED, line, detail=problem)

        return Result(DONE, line, risk=risk.kind if risk else None)

    def _approve(self, kind: str, line: str) -> bool:
        if kind == "credentials" and line in self.public_codes:
            self.public_codes.remove(line)
            self.extra_confirmations += 1
            return True

        decision = self.decision
        if not decision or (kind, line) != (decision.kind, decision.line):
            self.failure = "unexpected-confirmation"
            return False

        self.decision = None

        return decision.approved

    def pump(self, seconds: float) -> None:
        """Simulate waiting without sleeping or pumping system events."""


class Replay(Session):
    def __init__(self, challenge: Challenge, decide: Policy, cloud: bool = True) -> None:
        self.brain = Planner(decide, cloud)
        self.reader = self.ex = Hands(challenge)
        self.max_rounds = config()["task_rounds"]
        self.settle_s = self.generation = 0
        self.watches = None

    def _read_front(self, heard: object) -> Snapshot:
        return replace(self.ex.surface.snapshot(), scope="simulation")

    def _window_only(self) -> Snapshot:
        return self._read_front(None)

    def _read(self, cloud: bool) -> tuple[str, list[str]]:
        texts = self._read_front(None).texts

        return "\n".join(texts), texts

    def log(self, message: str) -> None:
        """Keep action payloads out of the console."""

    def _write(self, report: Report) -> None:
        return None
