from __future__ import annotations

from dataclasses import dataclass, field, replace

from ..actions import Action
from ..result import Result


@dataclass(frozen=True)
class Skill:
    name: str
    app: str                                 # bundle id of the app every step acts in
    steps: tuple[Action, ...]                # named-control lines; `{parameter}` marks a value the caller gives
    parameters: tuple[str, ...] = ()
    does: str = ""
    expects: tuple[str, ...] = ()            # seen once it worked: `row "{name}"`, `checkbox "Bold" on`
    wins: int = 0
    losses: int = 0
    is_on_trial: bool = False                # from a task that failed, and not yet seen to work in one that ended well

    @property
    def is_trusted(self) -> bool:
        """Whether its record allows it to run: a skill that fails more than it works is retired."""
        return self.losses < 2 or self.wins > 2 * self.losses

    @property
    def is_proven(self) -> bool:
        """Whether it may also run by itself: one on trial only runs when the planner names it."""
        return self.is_trusted and not self.is_on_trial

    def scored(self, worked: bool) -> Skill:
        """This skill with one more win, which ends a trial, or with one more loss that takes away half of its wins."""
        if worked:
            return replace(self, wins=self.wins + 1, is_on_trial=False)

        return replace(self, wins=self.wins // 2, losses=self.losses + 1)


@dataclass(frozen=True)
class Request:
    ask: str                                 # the user's words with `{parameter}` where a value was said
    lang: str
    lines: tuple[Action, ...]                # the `run` and `open_app` lines that carried it out
    wins: int = 0
    is_shipped: bool = False                 # it came with the app and is not in the person's file


@dataclass(frozen=True)
class App:
    bundle: str
    name: str
    effects: dict[str, tuple[str, ...]] = field(default_factory=dict)   # action line -> controls it brought up
    commands: dict[str, str] = field(default_factory=dict)              # item of a menu -> its shortcut


@dataclass(frozen=True)
class World:
    apps: dict[str, App] = field(default_factory=dict)
    skills: dict[str, Skill] = field(default_factory=dict)              # by name, unique across apps
    requests: tuple[Request, ...] = ()
    taken: tuple[str, ...] = ()              # the skills that came with the app and this world decides about since


@dataclass(frozen=True)
class Performed:
    action: Action                           # the line in named form, with its real values
    app: str                                 # bundle id in front when it ran
    app_name: str
    appeared: tuple[str, ...] = ()           # controls on the next read that were not on the one before
    state: str = ""                          # "on" or "off" once it ran, for a control that holds a state
    is_aside: bool = False                   # it only closed a window that was open before the task reached the app
    has_closed_a_menu: bool = False          # it ran on an open menu, which is not there on the next read


@dataclass(frozen=True)
class Episode:
    request: str
    lang: str
    steps: tuple[Performed | None, ...]      # None where a step cannot be found again: nothing is learned across it
    ran: tuple[Action, ...] = ()             # the `run` lines that were part of it, in order
    private: tuple[str, ...] = ()            # what is the user's in the steps that could not be kept
    broken: tuple[int, int] | None = None    # where the steps of the last `run` begin and end, when its skill was wrong
    values: tuple[str, ...] = ()             # what `again` lines changed, and into what
    is_whole: bool = True                    # the steps are all the request asked for: else it only tells what is the user's


@dataclass(frozen=True)
class Outcome:
    result: Result
    steps: tuple[Performed, ...] = ()
    is_verified: bool = False                # what the skill expects was seen, and was not there before
    is_at_fault: bool = False                # the skill itself was wrong, not the call, the user or a slow app
    is_shown: bool = False                   # a skill that knows nothing to expect changed the screen of its app
