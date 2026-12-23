from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from ..actions import Action
from ..asking import wants_words
from ..files.words import LIST, VERBS as FILE_VERBS
from ..result import TIMED, Result
from ..scope import SHEET
from ..snapshot import Snapshot
from ..textformat import missed_its_text
from . import controls, layers, store
from .learn import learn, learn_from_failure
from .name import name_skills, renamed
from .parameters import contents
from .schema import Episode, Outcome, Performed, Skill, World

if TYPE_CHECKING:
    from ..providers.base import Brain
    from ..session_types import Report

CHANGES_NOTHING = frozenset(("answer", "confirm", "done", "draw", "erase", "long", "look", "note", "read",
                             "wait", LIST))


@dataclass
class Trace:
    steps: list[Performed | None] = field(default_factory=list)
    ran: list[Action] = field(default_factory=list)
    used: set[str] = field(default_factory=set)                # names of the skills that did something or were wrong
    scores: dict[str, bool] = field(default_factory=dict)      # skill name -> whether its last run was seen to work
    private: list[str] = field(default_factory=list)           # what is the user's in steps that could not be kept
    broken: tuple[int, int] | None = None                      # the steps of the last `run`, when its skill was wrong
    items: list[tuple[Performed, ...]] = field(default_factory=list)     # what `again` did over, and each time it did
    values: list[str] = field(default_factory=list)            # the old and new values of those `again` lines
    is_verified: bool = False                                  # everything performed so far was seen to work
    is_shown: bool = True                                      # everything so far worked or changed its app
    before: Snapshot | None = None                             # the screen the last step ran on, until its effect is read
    taught: set[str] = field(default_factory=set)              # names of the skills that were learned from it
    older: dict[str, Skill] = field(default_factory=dict)      # the other skills it changed, as they were before
    is_wrong: bool = False                                     # the user said so: nothing is learned from it
    is_stopped: bool = False                                   # the user was stopping it or saying more when it ended
    prefix: str = ""                                           # the first part of the sentence, when it ran by itself

    def step(self, action: Action, snapshot: Snapshot, result: Result) -> None:
        """Keep one step a planner took, or a gap when its control cannot be found again."""
        if action.verb in CHANGES_NOTHING:
            return

        is_for_once = result.risk or result.fallback == TIMED or action.verb in FILE_VERBS
        named = None if is_for_once else controls.named(action, snapshot)
        app = snapshot.app or {}
        self.steps.append(None if named is None else Performed(
            named, str(app.get("bundle_id") or ""), str(app.get("name") or "")))
        if named is None:
            self.private += [value for value, _ in contents(controls.described(action, snapshot))]
        self.before, self.is_verified, self.is_shown = snapshot, False, False

    def saw(self, snapshot: Snapshot) -> None:
        """Take a read as the effect of the last step a planner took."""
        before, self.before = self.before, None
        last = self.steps[-1] if self.steps else None
        if before is not None and last is not None:
            seen = controls.witnessed(last, before, snapshot)
            self.steps[-1] = replace(seen, is_aside=self._is_aside(seen, before, snapshot))

    def performed(self, line: Action, outcome: Outcome) -> None:
        """Keep what a learned line did, and whether it was seen to work.

        What is seen at the end is the screen of the last line, so an earlier one only has to have changed its own.
        """
        start = len(self.steps)
        self.steps.extend(outcome.steps)
        self.is_verified = self.is_shown and outcome.is_verified
        self.is_shown = self.is_shown and (outcome.is_verified or outcome.is_shown or not outcome.steps)
        if line.verb != "run":
            return

        self.ran.append(line)
        if outcome.steps or outcome.is_at_fault:
            self.used.add(line.text or "")
        self.broken = (start, len(self.steps)) if outcome.is_at_fault else None
        if outcome.is_verified or outcome.is_at_fault:
            self.scores[line.text or ""] = outcome.is_verified

    def _is_aside(self, step: Performed, before: Snapshot, after: Snapshot) -> bool:
        """Whether the last step only closed a dialog or a chooser that was in the app when the task got there."""
        is_answer = step.action.verb == "press" and step.action.kind == "button"
        is_first = not any(earlier is None or earlier.app == step.app and earlier.action.verb != "open_app"
                           for earlier in self.steps[:-1])

        is_closed = after.is_windowless or bool(before.dialog) and not after.dialog
        is_same_app = (after.app or {}).get("bundle_id") == step.app
        # A sheet is read alone: once it closes, all of the window under it looks new.
        led_nowhere = is_same_app and (before.scope == SHEET or not step.appeared)

        return is_answer and is_first and is_closed and led_nowhere

    def changed(self, before: World, after: World) -> World:
        """Note what learning from this task changes, so that a correction can take it back."""
        self.taught |= after.skills.keys() - before.skills.keys()
        self.older |= {name: skill for name, skill in before.skills.items() if after.skills.get(name, skill) != skill}

        return after

    def repeated(self, line: Action, item: tuple[Performed, ...], outcome: Outcome) -> None:
        """Keep an item and how it went with other values, behind a gap: what is learned is one item, not the list."""
        self.values += line.arguments
        self.items += [item, outcome.steps] if outcome.result.ok else [item]
        self.steps.append(None)
        self.is_verified = self.is_shown = self.is_verified and outcome.is_verified


def keep(report: Report, trace: Trace, brain: Brain, is_whole: bool) -> None:
    """Score the skills that ran and, after a task that ended well, learn what it did.

    The words of a request are kept only when the whole of it was done here, and never from a task that failed by
    itself: it teaches what its steps brought up, and those that were seen to work as skills on trial.
    One that pressed a format without selecting the text it was asked for teaches nothing, however it ended.
    """
    learned: tuple[Skill, ...] = ()

    def change(world: World) -> World:
        nonlocal learned
        if trace.is_wrong or missed_its_text(report):
            return world

        known, world = world, _scored(world, trace, _ended_well(report))
        if _ended_well(report):
            episode = _episode(report, trace)
            world, learned = learn(world, replace(episode, is_whole=is_whole and not _told_more_than_its_end(report)))
        elif not (report.stopped or report.refused or trace.is_stopped):
            world = learn_from_failure(world, _episode(report, trace))

        return trace.changed(known, world)

    world = layers.update(change)
    if learned:
        names = name_skills(brain, _template(world, learned), report.lang, learned)
        store.update(lambda current: trace.changed(current, renamed(current, names)))


def _told_more_than_its_end(report: Report) -> bool:
    """Whether the user was told what the steps by themselves do not give: not so for closing words nobody asked for."""
    if not report.answer:
        return False

    return not report.is_answer_last or wants_words(report.transcript, report.lang)


def _episode(report: Report, trace: Trace) -> Episode:
    return Episode(report.transcript, report.lang, tuple(trace.steps), tuple(trace.ran), tuple(trace.private),
                   trace.broken, tuple(trace.values))


def _template(world: World, learned: tuple[Skill, ...]) -> str:
    """What was asked with the user's values taken out, or nothing when that is not known."""
    names = {skill.name for skill in learned}
    asked = (request.ask for request in reversed(world.requests) if any(line.text in names for line in request.lines))

    return next(asked, "")


def _ended_well(report: Report) -> bool:
    return report.finished and not (report.stopped or report.refused or report.error)


def _scored(world: World, trace: Trace, has_ended_well: bool) -> World:
    """Count how the skills that ran went. One on trial can only win in a task that ended well."""
    skills = dict(world.skills)
    for name in trace.scores.keys() & skills.keys():
        skill, worked = skills[name], trace.scores[name]
        if has_ended_well or not (worked and skill.is_on_trial):
            skills[name] = skill.scored(worked)

    return replace(world, skills=skills)
