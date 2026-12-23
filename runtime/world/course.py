from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import suppress
from dataclasses import dataclass, field
from itertools import chain
from threading import Thread
from typing import TYPE_CHECKING

from ..actions import Action
from ..awaited import depends_on_a_condition
from ..effects import Effect
from ..progress.effectmark import CHOSEN, ENTRY_SEPARATOR
from ..result import DONE, FAILED, STOPPED, Result
from ..standing import StandingNote
from ..textformat import formats_nothing, names_its_text
from . import match
from .again import repetition
from .forget import forget
from .name import choose
from .perform import Performer
from .program import Halted
from .record import Trace, keep
from .schema import Outcome, Skill, World

if TYPE_CHECKING:
    from ..providers.base import Brain
    from ..session_types import Report
    from ..snapshot import Snapshot

LEADS = ("Learned skills:", "What these lines brought up here before:", "In the menus of apps not in front:")
FOR_THE_SESSION = frozenset(("done", "look", "read", "wait", "long", "confirm"))


def in_background(work: Callable[[], None]) -> None:
    """Run work that must not hold the user's next command."""
    Thread(target=work, name="airflow-world", daemon=True).start()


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
    is_whole: bool = field(init=False)       # nothing of this request ran before the course began

    def __post_init__(self) -> None:
        self.is_whole = not self.history

    def begin(self, bundle: str) -> None:
        """Carry out a request that is already known, or the first part of it that is. A small planner chooses among
        the skills that are proven instead."""
        request, lang = self.report.transcript, self.report.lang
        is_conditional = depends_on_a_condition(request, lang)      # a learned line would run without checking it
        lines = () if is_conditional else match.known(self.world, request, lang, bundle)
        if lines:
            self.follow(chain(lines, (Action("done"),)), is_known=True)
            return

        needs_a_text = names_its_text(request, lang)
        self.skills = tuple(skill for skill in match.relevant(self.world, request, bundle)
                            if not (needs_a_text and formats_nothing(skill.steps)))
        proven = tuple(skill for skill in self.skills if skill.is_proven)
        if self.brain.cloud:
            if not is_conditional:
                self._begin_prefix(bundle)
        elif proven:
            self.follow(choose(self.brain, self.report, match.catalog(proven, self.world.apps)))

    def notes(self, bundle: str) -> list[str]:
        """What is known about the task and the app in front, for the planner's next turn."""
        known = self.world.apps.get(bundle)

        effects = match.effects_note(known, self.report.transcript) if known else ""
        commands = match.commands_note(self.world, self.report.transcript, bundle)

        notes = zip(LEADS, (self._catalog(), effects, commands), strict=True)

        return [StandingNote(f"{lead}\n{note}") for lead, note in notes if note]

    def follow(self, lines: Iterator[Action], *, is_known: bool = False) -> Action | None:
        """Perform lines that find their own controls until one fails, and give back the first that is the session's to run."""
        for line in lines:
            if line.verb == "done" and (self.trace.is_verified or is_known and self._is_carried_out()):
                self.report.finished = True
                return None
            if line.verb in FOR_THE_SESSION or line.target is not None:
                return line
            if line.verb == "answer":
                self.report.answer = line.text or ""
                continue
            if not self._perform(line):
                return None

        return None

    def record(self, action: Action, snapshot: Snapshot, result: Result) -> None:
        """Keep one ordinary step the planner took, in the form that finds its control again."""
        self.saw(snapshot)
        if result.ok:
            self.trace.step(action, snapshot, result)
        elif result.effect is Effect.PARTIAL:
            self.trace.steps.append(None)       # half a text stays in the field: what follows alone would not make it

    def saw(self, snapshot: Snapshot) -> None:
        """Take a read as the effect of the last step."""
        self.trace.saw(snapshot)

    def finish(self) -> None:
        """Learn from a task that ended, without holding the command that ends."""
        if not self.trace.steps and not self.trace.ran:
            return

        self.trace.is_stopped = self.performer.stopped()
        self.defer(self._keep)

    def forget(self) -> None:
        """Take back what this task taught or ran, because the user said that it was wrong."""
        with suppress(OSError, ValueError):  # an unsafe or full file is left as it is, as when learning
            forget(self.report, self.trace)

    def leave(self) -> None:
        """Teach nothing that is not written yet."""
        self.trace.is_wrong = True

    def _begin_prefix(self, bundle: str) -> None:
        """Carry out a known first part and leave the rest to the planner, when it is one that is told what ran."""
        report = self.report
        known = match.known_prefix(self.world, report.transcript, report.lang, bundle) if self.brain.sees_content else None
        if known is None:
            return

        self.trace.prefix, lines = known
        self.follow(iter(lines))

    def _keep(self) -> None:
        try:
            keep(self.report, self.trace, self.brain, self.is_whole)
        except (OSError, ValueError):        # an unsafe or full file teaches nothing; the task itself is done
            return

    def _perform(self, line: Action) -> bool:
        if line.verb == "again":
            outcome = self._repeat(line)
        else:
            outcome = self.performer.perform(line, self.world, self.report.lang)
            self.trace.performed(line, outcome)
        self._report(line, outcome)

        return outcome.result.ok

    def _is_carried_out(self) -> bool:
        """Whether a known request needs nobody else once all of its lines ran: they changed what is on screen, or
        the only one to ask is a selector, which would press again what is done and undo it."""
        return bool(self.trace.steps) and (self.trace.is_shown or not self.brain.cloud)

    def _repeat(self, line: Action) -> Outcome:
        """Do the last item of this task once more with other values."""
        screen = self.performer.look()
        self.saw(screen)
        try:
            again = repetition(line, self.trace, screen)
        except Halted as halted:
            return Outcome(Result(FAILED, line.line(), halted.reason))

        outcome = self.performer.perform(again.line, again.world, self.report.lang)
        self.trace.repeated(line, again.item, outcome)
        return outcome

    def _report(self, line: Action, outcome: Outcome) -> None:
        for step in outcome.steps:
            self.report.actions.append(self._entry(step.action, Result(DONE, step.action.line(), app=step.app_name)))
            self.report.goes_on_after_its_answer()
        if not outcome.result.ok:
            self.report.actions.append(self._entry(line, outcome.result))
            self.history.append(f"{line.line()}   -> {outcome.result.status}: {outcome.result.detail}")
        else:
            is_chosen = bool(outcome.steps) and outcome.steps[-1].has_closed_a_menu
            self.history.append(line.line() + (f"{ENTRY_SEPARATOR}{CHOSEN}" if is_chosen else ""))
        self.report.stopped = outcome.result.status == STOPPED
        if self.report.ms_to_first_action is None and outcome.steps:
            self.report.ms_to_first_action = self.elapsed_ms()

    def _entry(self, action: Action, result: Result) -> dict:
        return {"line": action.line(), "status": result.status, "detail": result.detail, "kind": action.kind,
                "verb": action.verb, "fallback": None, "risk": result.risk, "ms": result.ms, "label": action.label,
                "app": result.app, "drafted": False, "t": self.elapsed_ms()}

    def _catalog(self) -> str:
        return match.catalog(self.skills, self.world.apps) if self.skills else ""
