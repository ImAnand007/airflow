from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from ..actions import Action, parse_line
from ..failuretrace import record
from ..longtask import signature
from ..result import FAILED, REFUSED, STOPPED, Result
from ..snapshot import Snapshot
from .controls import holds, is_shown, sets_state
from .fields import fill, split_state
from .limits import MAX_LINE_CHARACTERS
from .parameters import as_effect
from .schema import App, Performed, Skill, World

BROKE = "this Mac failed while it did this, so part of it may have happened: look before doing it again"


class Halted(Exception):
    def __init__(self, reason: str, status: str = FAILED, risk: str | None = None, is_at_fault: bool = False) -> None:
        super().__init__(reason)
        self.reason, self.status, self.risk, self.is_at_fault = reason, status, risk, is_at_fault


@dataclass(frozen=True)
class Expected:
    control: Action
    state: str = ""
    is_given: bool = False                           # its name carries a value the caller gave

    @property
    def is_required(self) -> bool:
        """Whether the skill did not work without it: any other control may be missing with other values."""
        return self.is_given or bool(self.state)

    def is_on(self, screen: Snapshot) -> bool:
        """Whether a read shows it."""
        return holds(self.control, self.state, screen) if self.state else is_shown(self.control, screen)

    def text(self) -> str:
        """The entry as it is written in a skill."""
        return f"{self.control.line().removeprefix('press ')} {self.state}".strip()


@dataclass(frozen=True)
class Program:
    steps: tuple[Action, ...] = ()
    app: str = ""                                    # bundle id of a skill's app; "" for a planner's own line
    app_name: str = ""
    expects: frozenset[Expected] = frozenset()
    given: frozenset[Action] = frozenset()           # the steps whose control has a name the caller gave
    effects: Mapping[Action, tuple[Action, ...]] = field(default_factory=dict)      # what a step is known to bring up

    def goal(self, step: Action) -> str:
        """The state a step has to leave its control in, "" when the skill does not tell."""
        if not sets_state(step):
            return ""
        presses = [one for one in self.steps if sets_state(one) and _is_same_control(one, step)]
        states = [one.state for one in self.expects if one.state and _is_same_control(one.control, step)]

        return states[0] if len(presses) == len(states) == 1 else ""

    def is_awaited(self, step: Action, before: Snapshot) -> bool:
        """Whether a step is known to bring up controls, and none of them was on the screen it ran on."""
        controls = self.effects.get(step, ())

        return bool(controls) and not any(is_shown(control, before) for control in controls)

    def shown_on(self, screen: Snapshot) -> set[Expected]:
        """What is expected and on a read: another app in front shows none of it."""
        is_own = (screen.app or {}).get("bundle_id") == self.app

        return {one for one in self.expects if one.is_on(screen)} if is_own else set()

    def is_done(self, start: Snapshot | None, screen: Snapshot) -> bool:
        """Whether all that is expected shows. What was there before the steps that ran says nothing, unless they
        changed nothing: then there was nothing left to do."""
        has_changed = start is not None and signature(start) != signature(screen)
        was_there = has_changed and self.shown_on(start) == self.expects

        return bool(self.expects) and not was_there and self.shown_on(screen) == self.expects

    def reached_by(self, steps: Iterable[Performed]) -> set[Expected]:
        """The states that steps left in their controls, which may be gone from the screen by now."""
        return {one for step in steps if step.state for one in self.expects
                if one.state == step.state and _is_same_control(one.control, step.action)}

    def missing(self, seen: set[Expected]) -> set[Expected]:
        """What a run that worked always shows, and was not seen."""
        return {one for one in self.expects if one.is_required} - seen

    def is_enough(self, seen: set[Expected]) -> bool:
        """At least half of what is expected, and all of it that a run cannot work without."""
        return 2 * len(seen) >= len(self.expects) and not self.missing(seen)

    def account(self, reason: str, done: int) -> str:
        """Why a skill stopped, at which step, and what it had already done."""
        if not self.app:
            return reason

        lines = [step.line()[:MAX_LINE_CHARACTERS] for step in self.steps]
        place = f"step {done + 1} of {len(lines)}, {lines[done]}: " if done < len(lines) else ""
        return f"{place}{reason}. Already ran: {'; '.join(lines[:done]) or 'nothing'}"


def program_of(action: Action, world: World) -> Program:
    """The steps a line stands for: a skill's own, with the caller's values in them, or the line itself.

    Raises:
        Halted: No trusted skill has this name, or it takes another number of values.
    """
    if action.verb != "run":
        return Program((action,))

    skill = world.skills.get(action.text or "")
    if skill is None or not skill.is_trusted:
        raise Halted("no skill that works has this name; nothing ran")
    if len(action.arguments) != len(skill.parameters):
        raise Halted(f"it takes {len(skill.parameters)} values ({', '.join(skill.parameters)}); nothing ran")

    app = world.apps.get(skill.app) or App(skill.app, "")
    return _with_values(skill, app, dict(zip(skill.parameters, action.arguments, strict=True)))


def is_foreseen(step: Action, app: App | None) -> bool:
    """Whether some line is known to have brought up the control of this step in its app."""
    controls = (control for brought_up in app.effects.values() for control in brought_up) if app else ()

    return any(_is_same_control(_control(control), step) for control in controls)


def _with_values(skill: Skill, app: App, values: dict[str, str]) -> Program:
    steps = tuple(fill(step, values) for step in skill.steps)
    pairs = list(zip(steps, skill.steps, strict=True))

    return Program(steps, skill.app, app.name, frozenset(_expected(entry, values) for entry in skill.expects),
                   given=frozenset(step for step, written in pairs if step.label != written.label),
                   effects={step: tuple(map(_control, _brought_up(written, app))) for step, written in pairs})


def _brought_up(written: Action, app: App) -> tuple[str, ...]:
    return app.effects.get(written.line()) or app.effects.get(as_effect(written).line(), ())


def _expected(entry: str, values: dict[str, str]) -> Expected:
    described, state = split_state(entry)
    written = _control(described)
    control = fill(written, values)

    return Expected(control, state, is_given=control.label != written.label)


def _control(described: str) -> Action:
    return parse_line(f"press {described}") or Action("press")


def _is_same_control(one: Action, other: Action) -> bool:
    return (one.kind, one.label) == (other.kind, other.label)


def halted_by(error: Exception) -> Halted:
    """Why a program ended: what halted it, or a fault of this Mac, which is written down."""
    if isinstance(error, Halted):
        return error

    record("learned", error)

    return Halted(BROKE)


def require_success(result: Result) -> None:
    """End the program when a step did not run.

    Raises:
        Halted: The step failed, was refused or was stopped.
    """
    if result.ok:
        return

    status = result.status if result.status in (REFUSED, STOPPED) else FAILED
    raise Halted(result.detail or result.status, status, result.risk)
