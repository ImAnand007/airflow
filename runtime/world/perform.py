from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from ..actions import Action
from ..effects import Effect
from ..grounding import words
from ..result import DONE, FAILED, STALE, Result
from ..safety import classify
from ..snapshot import Element, Snapshot
from . import limits
from .controls import holds, is_flip, is_shown, resolve, turns_off
from .ports import Area, Runner
from .program import Expected, Halted, Program, halted_by, is_foreseen, program_of, require_success
from .reasons import ALREADY_ON, ANOTHER_APP, find_obstacle
from .schema import App, Outcome, Performed, World
from .seek import Search, may_be_out_of_view
from .sight import Sight, is_whole
from .submenu import Unfolding, find_opener

ALREADY_SO = Result(DONE, "", effect=Effect.VERIFIED)      # a step whose control has the wanted state: nothing is sent


@dataclass(frozen=True)
class Performer:
    executor: Runner
    look: Callable[[], Snapshot]
    pump: Callable[[float], None]
    clock: Callable[[], float]
    stopped: Callable[[], bool]
    is_allowed: Callable[[Action], bool] = lambda action: True
    has_seen: Callable[[Action], bool] = lambda action: True      # whether the control was on the screen the line answers
    areas_around: Callable[[Sequence[object]], Sequence[Area]] = lambda handles: ()     # what scrolls these elements
    opens_a_menu: Callable[[Element], bool] = lambda item: False      # whether an app says that a menu item opens another

    def perform(self, action: Action, world: World, lang: str) -> Outcome:
        """Carry out a line that finds its own controls, each step on a fresh read of the right app.

        Args:
            action: A `run` of a skill, or a line that names its control by kind and name.
            world: What is known: its skills, and the apps they act in.
            lang: The language code the executor speaks.

        Returns:
            The result of the whole line, the steps that ran, whether its effect was seen and whether a
            failure is the skill's own.
        """
        started, attempt = self.clock(), _Attempt(self, lang=lang, apps=world.apps)
        is_verified = is_at_fault = False
        try:
            is_verified = attempt.carry_out(program_of(action, world))
            result = replace(attempt.result, effect=Effect.VERIFIED if is_verified else None)
        except Exception as error:  # noqa: BLE001 - what ran before it has to be told, or it would be done again
            halted = halted_by(error)
            is_at_fault = halted.is_at_fault
            account = attempt.program.account(halted.reason, len(attempt.steps))
            result = Result(halted.status, "", account, risk=halted.risk)

        result = replace(result, action=action.line(), ms=round((self.clock() - started) * 1e3, 1))
        return Outcome(result, tuple(attempt.steps), is_verified, is_at_fault, result.ok and attempt.is_shown)


@dataclass
class _Attempt(Sight):
    lang: str = ""
    apps: Mapping[str, App] = field(default_factory=dict)
    program: Program = Program()
    app: str = ""                                    # bundle id of the app that has to be in front
    result: Result = field(default_factory=lambda: Result(FAILED, ""))
    start: Snapshot | None = None                    # the screen the first step ran on
    has_opened: bool = False                         # the app was not in front and had to be opened

    @property
    def is_shown(self) -> bool:
        """Whether a skill with nothing to expect changed the screen of its app with its last step."""
        return bool(self.program.app) and not self.program.expects and self.front == self.app and self.has_moved

    def carry_out(self, program: Program) -> bool:
        """Run every step in order, and say whether their effect was seen."""
        self.program = program
        self._reach_the_app()
        for step in program.steps:
            self._see_the_last_step(step)
            self._take(step)

        return self._is_confirmed()

    def _reach_the_app(self) -> None:
        """Bring the skill's app to the front."""
        self.look()
        self.app = self.program.app or self.front
        if self.front == self.app:
            self._require_permission(self.program.steps)
            return
        if not self.program.app_name:
            raise Halted("the name of its app is not known")

        opening = Action("open_app", text=self.program.app_name)
        self._require_permission((opening, *self.program.steps))
        require_success(self.performer.executor.run(opening, None, self.lang))
        self._await_the_app()
        self.has_opened, self.has_moved, self.moved_at = True, False, float("-inf")

    def _await_the_app(self) -> None:
        started = self.performer.clock()
        self.look()
        while self.front != self.app:
            if self.has_waited(started, limits.STEP):
                raise Halted(ANOTHER_APP)
            self.look_again()

    def _patience(self, step: Action) -> limits.Patience:
        """How long a step may wait: a first one whose control is not coming has to be a cheap miss."""
        if self.steps:
            return limits.STEP
        if self.has_opened:
            is_loading = self.has_moved or not is_whole(self.screen)
            return limits.STEP if is_loading else limits.FIRST_STEP
        is_guess = bool(step.kind) and not is_foreseen(step, self.apps.get(self.app))

        return limits.FIRST_STEP if self.program.app or is_guess else limits.STEP

    def _require_permission(self, lines: tuple[Action, ...]) -> None:
        if not all(map(self.performer.is_allowed, lines)):
            raise Halted("what was asked does not allow every step of it")

    def _see_the_last_step(self, step: Action) -> None:
        """Read the screen the next step runs on, once it shows what the last step did.

        A control that could already be used before the last step proves nothing by being there: a new
        note that is still opening leaves the keyboard in the old one.
        """
        if self.before is None:
            return
        if self.result.verified or resolve(step, self.before) is None:
            self.look()
        else:
            self.settle()

        started = self.performer.clock()
        while self._is_pending() and not self.has_waited(started, limits.STEP):
            self.look_again()
        if self._is_pending():
            self._refuse_unseen(step)

    def _is_pending(self) -> bool:
        """Whether the last step still has to turn its control, or to bring up what it is known to."""
        last = self.steps[-1].action
        goal = self.program.goal(last)
        if goal:
            return is_shown(last, self.screen) and not holds(last, goal, self.screen)

        return not self.has_moved and self.program.is_awaited(last, self.before)

    def _refuse_unseen(self, step: Action) -> None:
        """Nothing is applied over a control that did not turn, and no blind key or text goes to an old screen."""
        has_goal = bool(self.program.goal(self.steps[-1].action))
        if has_goal or not step.kind:
            raise Halted("the last step has not shown its effect", is_at_fault=has_goal and self._is_plain_screen())

    def _take(self, step: Action) -> None:
        """Run one step as soon as the screen allows it."""
        started, has_searched = self.performer.clock(), False
        result = self._try(step)
        while result is None or (result.status == STALE and not result.risk):      # stale: nothing was sent
            has_waited = self.has_waited(started, self._patience(step))
            is_due = not has_searched and (has_waited or self._holds_still(started))
            if is_due and (opener := find_opener(step, self.screen, self.performer.opens_a_menu)) is not None:
                has_searched, step = True, Unfolding(self, step, self.lang).run(opener) or step
                has_waited = not is_shown(step, self.screen)
            if not has_searched and is_due and self._is_further_on(step):
                has_searched = True
                Search(self, step, self.lang).run()
            elif has_waited:
                raise self._miss(step, result)
            else:
                self.look_again()
            result = self._try(step)

        require_success(result)
        is_sent = result is not ALREADY_SO
        self.start = self.start or self.screen
        self.before, self.has_moved, self.result = self.screen if is_sent else None, False, result
        self.steps.append(Performed(step, self.app, str(self.screen.app.get("name") or ""),
                                    state="" if is_sent else self.program.goal(step)))

    def _try(self, step: Action) -> Result | None:
        if self.front != self.app:
            return None
        goal = self.program.goal(step)
        if goal and holds(step, goal, self.screen):
            return ALREADY_SO
        ready = self._ready(step)
        if ready is None:
            return None

        self._refuse_blind(step)
        if self.program.app and not goal and is_flip(step, self.screen):
            raise Halted("its control is on or off, and which one is wanted is not known")
        if not self.program.app and turns_off(step, self.screen) and not self.performer.has_seen(step):
            raise Halted(ALREADY_ON)
        if (risk := classify(ready, self.screen)) is not None:
            raise Halted(f"it needs a look at the screen first ({risk.kind})", risk=risk.kind)

        self.stop_if_asked()
        return self.performer.executor.run(ready, self.screen, self.lang)

    def _ready(self, step: Action) -> Action | None:
        """The step as it may run on the last read. A planner that writes a key has seen where it goes."""
        is_own_key = not self.program.app and step.verb == "key" and not step.kind

        return step if is_own_key else resolve(step, self.screen)

    def _holds_still(self, started: float) -> bool:
        """Whether nothing more is coming, which is clear sooner before a first step: nothing led to its control."""
        hold = limits.STILL_AFTER_SECONDS if self.steps else limits.SEEK_AFTER_SECONDS

        return self.performer.clock() - started >= hold

    def _is_further_on(self, step: Action) -> bool:
        """Whether to scroll for a control: its app is read, still and uncovered, and shows only a part of a list."""
        return self._is_plain_screen() and may_be_out_of_view(step, self.screen)

    def _miss(self, step: Action, result: Result | None) -> Halted:
        """Why a step ran out of time, and whether the skill names a control its app does not have."""
        if result is not None:
            return Halted(result.detail or result.status)
        is_unknown = bool(step.kind) and step not in self.program.given and not is_shown(step, self.screen)
        is_done = self.program.is_done(self.start if self.steps else None, self.screen)

        obstacle = find_obstacle(step, self.screen, is_app_in_front=self.front == self.app)

        return Halted(obstacle, is_at_fault=is_unknown and not is_done and self._is_plain_screen())

    def _refuse_blind(self, step: Action) -> None:
        """A skill never starts with keys or text that would land in a dialog the user left open."""
        is_blind = bool(self.program.app) and not self.steps and not step.kind
        if is_blind and (self.screen.dialog or self.screen.context_menu):
            raise Halted("a dialog or a menu is open")

    def _is_confirmed(self) -> bool:
        """Wait for what the skill expects, and say whether the last step brought up any of it.

        A control that was there before the first step, or before the last one, proves nothing, unless the
        last step had nothing left to do.
        """
        earlier = [screen for screen in (self.start, self.before) if screen is not None]
        news = {one for one in self.program.expects if not any(one.is_on(screen) for screen in earlier)}
        if news or self._shows_at_once():
            self.look()
        else:
            self.settle()

        self._await_evidence(news)
        seen = self._seen()
        self._require_evidence(seen)
        if not self.program.expects:
            return self.result.verified

        is_news = not news.isdisjoint(self.program.shown_on(self.screen))
        return self.program.is_enough(seen) and (is_news or self.before is None)

    def _shows_at_once(self) -> bool:
        """Whether one read is enough: nothing was sent, or nothing is left to wait for."""
        if self.before is None:
            return True
        front, last = self.before.app or {}, self.steps[-1].action
        names = {words(str(front.get(key) or "")) for key in ("name", "bundle_id")}
        was_in_front = last.verb == "open_app" and words(last.text or "") in names

        return not self.program.expects and (self.result.verified or was_in_front)

    def _await_evidence(self, news: set[Expected]) -> None:
        """Read until enough of what is expected shows, then only while the screen still moves."""
        started = self.performer.clock()
        while not self.program.is_enough(seen := self._seen()):
            if self.has_waited(started, limits.EVIDENCE if self.program.missing(seen) else limits.HINT):
                return
            self.look_again()

        if self.before is not None and news and news.isdisjoint(self.program.shown_on(self.screen)):
            self.settle()

    def _require_evidence(self, seen: set[Expected]) -> None:
        if not (missing := self.program.missing(seen)):
            return

        names = ", ".join(sorted(one.text() for one in missing))
        raise Halted(f"every step ran, but this was not seen: {names}", is_at_fault=self._is_plain_screen())

    def _seen(self) -> set[Expected]:
        return self.program.shown_on(self.screen) | self.program.reached_by(self.steps)

    def _is_plain_screen(self) -> bool:
        """Whether a skill that misses something here is wrong: all of its app is read, still and uncovered."""
        is_covered = bool(self.screen.dialog) or self.screen.context_menu
        is_its_own = bool(self.program.app) and self.front == self.app

        return is_its_own and not is_covered and is_whole(self.screen) and not self.is_moving
