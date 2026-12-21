from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Protocol

from ..actions import Action, parse_line
from ..effects import Effect
from ..longtask import signature
from ..result import FAILED, REFUSED, STALE, STOPPED, Result
from ..safety import classify
from ..settling import Waits, settle_until_stable
from ..snapshot import Snapshot
from .controls import appeared, is_shown, resolve
from .schema import Outcome, Performed, World

CHANGES_APP = frozenset(("open_app", "open_path", "open_url"))
STEP_WAIT_IN_SECONDS = 3.0
FIRST_WAIT_IN_SECONDS = 1.0            # for a skill whose app was already in front: a miss has to be cheap
EVIDENCE_WAIT_IN_SECONDS = 2.0
POLL_IN_SECONDS = 0.05
SETTLE = Waits(poll_s=0.03, quiet_s=0.05, watch_quiet_s=0.0, first_s=0.0, maximum_s=0.6)
MAX_LINE_CHARACTERS = 80               # of each line that ran, in the account a failure gives


class Runner(Protocol):
    def run(self, action: Action, snap: Snapshot | None, lang_code: str) -> Result: ...


class _Halted(Exception):
    def __init__(self, reason: str, status: str = FAILED, risk: str | None = None) -> None:
        super().__init__(reason)
        self.reason, self.status, self.risk = reason, status, risk


@dataclass(frozen=True)
class _Program:
    steps: tuple[Action, ...] = ()
    app: str = ""                                    # bundle id of a skill's app; "" for a planner's own line
    app_name: str = ""
    expects: tuple[Action, ...] = ()
    required: frozenset[Action] = frozenset()        # the expected controls that carry a value the caller gave


@dataclass(frozen=True)
class Performer:
    executor: Runner
    look: Callable[[], Snapshot]
    pump: Callable[[float], None]
    clock: Callable[[], float]
    stopped: Callable[[], bool]

    def perform(self, action: Action, world: World, lang: str) -> Outcome:
        """Carry out a line that finds its own controls, each step on a fresh read of the right app.

        Args:
            action: A `run` of a skill, or a line that names its control by kind and name.
            world: What is known: its skills, and the apps they act in.
            lang: The language code the executor speaks.

        Returns:
            The result of the whole line, the steps that ran, and whether its effect was seen.
        """
        started, attempt = self.clock(), _Attempt(self, lang)
        try:
            is_verified = attempt.carry_out(_program(action, world))
            result = replace(attempt.result, effect=Effect.VERIFIED if is_verified else None)
        except _Halted as halted:
            is_verified = False
            result = Result(halted.status, "", attempt.account(halted.reason), risk=halted.risk)

        result = replace(result, action=action.line(), ms=round((self.clock() - started) * 1e3, 1))
        return Outcome(result, tuple(attempt.steps), is_verified)


@dataclass
class _Attempt:
    performer: Performer
    lang: str
    program: _Program = _Program()
    app: str = ""                                    # bundle id of the app that has to be in front
    steps: list[Performed] = field(default_factory=list)
    result: Result = field(default_factory=lambda: Result(FAILED, ""))
    screen: Snapshot = field(default_factory=lambda: Snapshot({}))
    start: Snapshot | None = None                    # the screen the first step ran on
    before: Snapshot | None = None                   # the screen the last step ran on

    def carry_out(self, program: _Program) -> bool:
        """Run every step in order, and say whether their effect was seen."""
        self.program = program
        limit = self._reach_the_app()
        for step in program.steps:
            self._see_the_last_step(step)
            self._take(step, limit)
            limit = STEP_WAIT_IN_SECONDS

        return self._is_confirmed()

    def account(self, reason: str) -> str:
        """Why a skill stopped, at which step, and what it had already done."""
        if not self.program.app:
            return reason

        lines, done = [step.line()[:MAX_LINE_CHARACTERS] for step in self.program.steps], len(self.steps)
        place = f"step {done + 1} of {len(lines)}, {lines[done]}: " if done < len(lines) else ""
        return f"{place}{reason}. Already ran: {'; '.join(lines[:done]) or 'nothing'}"

    def _reach_the_app(self) -> float:
        """Bring the skill's app to the front, and say how long its first step may wait."""
        self._look()
        self.app = self.program.app or self._front()
        if self._front() == self.app:
            return FIRST_WAIT_IN_SECONDS if self.program.app else STEP_WAIT_IN_SECONDS
        if not self.program.app_name:
            raise _Halted("the name of its app is not known")

        _require_success(self.performer.executor.run(Action("open_app", text=self.program.app_name), None, self.lang))
        self._look()
        return STEP_WAIT_IN_SECONDS

    def _see_the_last_step(self, step: Action) -> None:
        """Read the screen the next step runs on, once it shows what the last step did.

        A control that could already be used before the last step proves nothing by being there: a new
        note that is still opening leaves the keyboard in the old one.
        """
        if self.before is None:
            return
        if self.result.verified or resolve(step, self.before) is None:
            self._look()
            return

        self._settle()

    def _take(self, step: Action, limit: float) -> None:
        """Run one step as soon as the screen allows it."""
        deadline = self.performer.clock() + limit
        result = self._try(step)
        while result is None or (result.status == STALE and not result.risk):      # stale: nothing was sent
            if self.performer.clock() >= deadline:
                _require_success(result or Result(FAILED, "", self._obstacle(step)))
            self._look_again()
            result = self._try(step)

        _require_success(result)
        self.start = self.start or self.screen
        self.before, self.result = self.screen, result
        self.steps.append(Performed(step, self.app, str(self.screen.app.get("name") or "")))

    def _try(self, step: Action) -> Result | None:
        ready = resolve(step, self.screen) if self._front() == self.app else None
        if ready is None:
            return None

        self._refuse_blind(step)
        risk = classify(ready, self.screen)
        if risk is not None:
            raise _Halted(f"it needs a look at the screen first ({risk.kind})", risk=risk.kind)

        self._stop_if_asked()
        return self.performer.executor.run(ready, self.screen, self.lang)

    def _refuse_blind(self, step: Action) -> None:
        """A skill never starts with keys or text that would land in a dialog the user left open."""
        is_blind = bool(self.program.app) and not self.steps and not step.kind
        if is_blind and (self.screen.dialog or self.screen.context_menu):
            raise _Halted("a dialog or a menu is open")

    def _is_confirmed(self) -> bool:
        """Wait for what the skill expects, and say whether the last step brought up any of it.

        A control that was there before the first step, or before the last one, proves nothing.
        """
        earlier = [screen for screen in (self.start, self.before) if screen is not None]
        news = {control for control in self.program.expects if not any(is_shown(control, one) for one in earlier)}
        if news:
            self._look()
        else:
            self._settle()

        deadline = self.performer.clock() + EVIDENCE_WAIT_IN_SECONDS
        while not (self._shows_enough() and (not news or news & self._shown())) and self.performer.clock() < deadline:
            self._look_again()

        self._require_evidence()
        return bool(news & self._shown()) if self.program.expects else self.result.verified

    def _require_evidence(self) -> None:
        if self._shows_enough():
            return

        shown = self._shown()
        names = ", ".join(control.line().partition(" ")[2] for control in self.program.expects if control not in shown)
        raise _Halted(f"every step ran, but this was not seen: {names}")

    def _shows_enough(self) -> bool:
        """At least half of what is expected, and all of it that carries a value the caller gave."""
        shown = self._shown()

        return 2 * len(shown) >= len(self.program.expects) and self.program.required <= shown

    def _shown(self) -> set[Action]:
        """What is expected and on the last read: another app in front shows none of it."""
        if self._front() != self.app:
            return set()

        return {control for control in self.program.expects if is_shown(control, self.screen)}

    def _look(self) -> Snapshot:
        self._stop_if_asked()
        self.screen = self.performer.look()
        if self.before is not None:
            self.steps[-1] = self._witnessed(self.steps[-1], self.before)

        return self.screen

    def _look_again(self) -> None:
        self.performer.pump(POLL_IN_SECONDS)
        self._look()

    def _settle(self) -> None:
        """Read until the screen moved away from what the last step ran on and held still."""
        settle_until_stable(self._look, signature(self.before), SETTLE, clock=self.performer.clock,
                            pump=self.performer.pump, stopped=self.performer.stopped)
        self._stop_if_asked()

    def _witnessed(self, step: Performed, before: Snapshot) -> Performed:
        """The last step with what it brought up, in the app it opened when that is what it does."""
        news = appeared(before, self.screen)
        if step.action.verb not in CHANGES_APP:
            return replace(step, appeared=news) if self._front() == self.app else step

        name = str(self.screen.app.get("name") or step.app_name)
        return replace(step, app=self._front() or step.app, app_name=name, appeared=news)

    def _front(self) -> str:
        return str(self.screen.app.get("bundle_id") or "")

    def _stop_if_asked(self) -> None:
        if self.performer.stopped():
            raise _Halted("stopped", STOPPED)

    def _obstacle(self, step: Action) -> str:
        """Why a step could not run on the last read, without quoting what was on the screen."""
        if self._front() != self.app:
            return "another app is in front"
        over = f"; a {self.screen.dialog} is open" if self.screen.dialog else ""
        if not step.kind:
            return f"no editable field has the keyboard{over}"
        if is_shown(step, self.screen):
            return f"its control is disabled, repeated or without the keyboard{over}"

        return f"its control is not on the screen{over}"


def _require_success(result: Result) -> None:
    if result.ok:
        return

    status = result.status if result.status in (REFUSED, STOPPED) else FAILED
    raise _Halted(result.detail or result.status, status, result.risk)


def _program(action: Action, world: World) -> _Program:
    """The steps a line stands for: a skill's own, with the caller's values in them, or the line itself."""
    if action.verb != "run":
        return _Program((action,))

    skill = world.skills.get(action.text or "")
    if skill is None or not skill.is_trusted:
        raise _Halted("no skill that works has this name; nothing ran")
    if len(action.arguments) != len(skill.parameters):
        raise _Halted(f"it takes {len(skill.parameters)} values ({', '.join(skill.parameters)}); nothing ran")

    values = {f"{{{name}}}": given for name, given in zip(skill.parameters, action.arguments, strict=True)}
    templates = [parse_line(f"press {control}") for control in skill.expects]
    expects = {template: _filled(template, values) for template in templates if template is not None}
    required = frozenset(filled for template, filled in expects.items() if filled != template)
    app = world.apps.get(skill.app)

    return _Program(tuple(_filled(step, values) for step in skill.steps), skill.app, app.name if app else "",
                    tuple(expects.values()), required)


def _filled(action: Action, values: dict[str, str]) -> Action:
    """The line with every value in its place, in one pass: a value that holds braces is only text."""
    if not values:
        return action
    places = re.compile("|".join(map(re.escape, values)))

    def fill(text: str) -> str:
        return places.sub(lambda place: values[place[0]], text)

    return replace(action, text=None if action.text is None else fill(action.text), label=fill(action.label))
