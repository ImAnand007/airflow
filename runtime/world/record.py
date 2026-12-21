from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from ..actions import Action
from ..snapshot import Snapshot
from ..result import FAILED, Result
from . import controls, store
from .learn import learn
from .name import name_skills, renamed
from .perform import CHANGES_APP
from .schema import Episode, Outcome, Performed, Skill, World

if TYPE_CHECKING:
    from ..providers.base import Brain
    from ..session_types import Report

CHANGES_NOTHING = frozenset(("answer", "confirm", "done", "draw", "erase", "long", "look", "note", "read", "wait"))


@dataclass
class Trace:
    steps: list[Performed | None] = field(default_factory=list)
    ran: list[Action] = field(default_factory=list)
    scores: dict[str, bool] = field(default_factory=dict)      # skill name -> whether its last run was seen to work
    is_recalled: bool = False                                  # the request itself was known
    is_verified: bool = False                                  # everything performed so far was seen to work
    before: Snapshot | None = None                             # the screen the last step ran on, until its effect is read

    def step(self, action: Action, snapshot: Snapshot, result: Result) -> None:
        """Keep one step a planner took, or a gap when its control cannot be found again."""
        if action.verb in CHANGES_NOTHING:
            return

        named = None if result.risk else controls.named(action, snapshot)
        app = snapshot.app or {}
        self.steps.append(None if named is None else Performed(
            named, str(app.get("bundle_id") or ""), str(app.get("name") or "")))
        self.before, self.is_verified = snapshot, False

    def saw(self, snapshot: Snapshot) -> None:
        """Take a read as the effect of the last step a planner took."""
        before, self.before = self.before, None
        last = self.steps[-1] if self.steps else None
        if before is None or last is None:
            return

        app = (snapshot.app or {}) if last.action.verb in CHANGES_APP else {}
        self.steps[-1] = replace(last, appeared=controls.appeared(before, snapshot),
                                 app=str(app.get("bundle_id") or last.app),
                                 app_name=str(app.get("name") or last.app_name))

    def performed(self, line: Action, outcome: Outcome) -> None:
        """Keep what a learned line did, and whether it was seen to work."""
        is_first = not self.steps
        self.steps.extend(outcome.steps)
        self.is_verified = outcome.is_verified and (is_first or self.is_verified)
        if line.verb != "run":
            return

        self.ran.append(line)
        if outcome.is_verified or (outcome.result.status == FAILED and not outcome.result.risk):
            self.scores[line.text or ""] = outcome.is_verified


def keep(report: Report, trace: Trace, brain: Brain) -> None:
    """Score the skills that ran and, after a task that ended well, learn what it did."""
    learned: tuple[Skill, ...] = ()

    def change(world: World) -> World:
        nonlocal learned
        world = _scored(world, trace)
        if _ended_well(report):
            request = "" if report.answer else report.transcript
            world, learned = learn(world, Episode(request, report.lang, tuple(trace.steps), tuple(trace.ran)))
        return world

    world = store.update(change)
    if learned:
        names = name_skills(brain, _template(world, learned), report.lang, learned)
        store.update(lambda current: renamed(current, names))


def _template(world: World, learned: tuple[Skill, ...]) -> str:
    """What was asked with the user's values taken out, or nothing when that is not known."""
    names = {skill.name for skill in learned}
    asked = (request.ask for request in reversed(world.requests) if any(line.text in names for line in request.lines))

    return next(asked, "")


def _ended_well(report: Report) -> bool:
    return report.finished and not (report.stopped or report.refused or report.error)


def _scored(world: World, trace: Trace) -> World:
    skills = {name: skill.scored(trace.scores[name]) if name in trace.scores else skill
              for name, skill in world.skills.items()}

    return replace(world, skills=skills)
