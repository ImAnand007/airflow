from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from itertools import chain
from threading import Thread
from typing import TYPE_CHECKING

from ..actions import Action
from ..result import DONE, STOPPED, Result
from . import match
from .name import choose
from .perform import Performer
from .record import Trace, keep
from .schema import Outcome, Skill, World

if TYPE_CHECKING:
    from ..providers.base import Brain
    from ..session_types import Report
    from ..snapshot import Snapshot

LEADS = ("Learned skills:", "What these lines brought up here before:")
ENDS_THE_REPLY = frozenset(("look", "read", "wait", "long", "confirm"))


def in_background(work: Callable[[], None]) -> None:
    """Run work that must not hold the user's next command."""
    Thread(target=work, name="freefall-world", daemon=True).start()


@dataclass
class Course:
    report: Report
    history: list[str]
    performer: Performer
    brain: Brain
    elapsed_ms: Callable[[], float]
    defer: Callable[[Callable[[], None]], None]
    world: World
    trace: Trace = field(default_factory=Trace)
    skills: tuple[Skill, ...] = ()

    def begin(self, bundle: str) -> None:
        """Carry out a request that is already known, or let a small planner choose among learned skills."""
        request, lang = self.report.transcript, self.report.lang
        lines = match.known(self.world, request, lang)
        if lines:
            self.trace.is_recalled = True
            self.follow(chain(lines, (Action("done"),)))
            return

        self.skills = match.relevant(self.world, request, bundle)
        if self.skills and not self.brain.cloud:
            self.follow(choose(self.brain, self.report, self._catalog()))

    def notes(self, bundle: str) -> list[str]:
        """What is known about the task and the app in front, for the planner's next turn."""
        known = self.world.apps.get(bundle)

        effects = match.effects_note(known) if known else ""

        return [f"{LEADS[place]}\n{note}" for place, note in enumerate((self._catalog(), effects)) if note]

    def follow(self, lines: Iterator[Action]) -> bool:
        """Perform lines that find their own controls until one stops; whether the planner goes on from there."""
        for line in lines:
            if line.verb == "done":
                self.report.finished = self.trace.is_verified
                return not self.report.finished
            if line.verb == "answer":
                self.report.answer = line.text or ""
                continue
            if line.verb in ENDS_THE_REPLY or line.target is not None:
                return True
            if not self._perform(line):
                return not self.report.stopped

        return True

    def record(self, action: Action, snapshot: Snapshot, result: Result) -> None:
        """Keep one ordinary step the planner took, in the form that finds its control again."""
        self.saw(snapshot)
        if result.ok:
            self.trace.step(action, snapshot, result)

    def saw(self, snapshot: Snapshot) -> None:
        """Take a read as the effect of the last step."""
        self.trace.saw(snapshot)

    def finish(self) -> None:
        """Learn from a task that ended well, without holding the command that ends."""
        if not self.trace.steps and not self.trace.ran:
            return

        self.defer(self._keep)

    def _keep(self) -> None:
        try:
            keep(self.report, self.trace, self.brain)
        except (OSError, ValueError):        # an unsafe or full file teaches nothing; the task itself is done
            return

    def _perform(self, line: Action) -> bool:
        outcome = self.performer.perform(line, self.world, self.report.lang)
        self.trace.performed(line, outcome)
        self._report(line, outcome)

        return outcome.result.ok

    def _report(self, line: Action, outcome: Outcome) -> None:
        for step in outcome.steps:
            self.report.actions.append(self._entry(step.action, Result(DONE, step.action.line(), app=step.app_name)))
        if not outcome.result.ok:
            self.report.actions.append(self._entry(line, outcome.result))
            self.history.append(f"{line.line()}   -> {outcome.result.status}: {outcome.result.detail}")
        else:
            self.history.append(line.line())
        self.report.stopped = outcome.result.status == STOPPED
        if self.report.ms_to_first_action is None and outcome.steps:
            self.report.ms_to_first_action = self.elapsed_ms()

    def _entry(self, action: Action, result: Result) -> dict:
        return {"line": action.line(), "status": result.status, "detail": result.detail, "kind": action.kind,
                "verb": action.verb, "fallback": None, "risk": result.risk, "ms": result.ms, "label": action.label,
                "app": result.app, "drafted": False, "t": self.elapsed_ms()}

    def _catalog(self) -> str:
        return match.catalog(self.skills, self.world.apps) if self.skills else ""
