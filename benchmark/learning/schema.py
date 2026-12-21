from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

START = "start"                      # the screen an app opens on


@dataclass(frozen=True)
class Control:
    key: str                         # what it is for: the same one after its label or its place changed
    kind: str
    label: str
    opens: str = ""                  # the screen of its app that it leads to
    leaves: str = ""                 # what it gets done, with `{key}` for what was typed in a field


@dataclass(frozen=True)
class App:
    name: str
    screens: Mapping[str, tuple[Control, ...]]


@dataclass(frozen=True)
class Step:
    verb: str
    control: str = ""                # the key of a control
    text: str = ""


@dataclass(frozen=True)
class Route:
    apps: tuple[App, ...]
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class Task:
    name: str
    lang: str
    request: str                     # `{value}` stands for what the user names, here and in what follows
    other_words: str
    values: tuple[str, str]
    leaves: tuple[str, ...]
    route: Route
    changed: Route                   # the same task once a control was renamed or moved
    skills: Mapping[str, str]        # what the planner calls the skill it learned in each app, in order
    others: Mapping[str, str] = field(default_factory=dict)    # what fills a parameter that is not the value


@dataclass(frozen=True)
class Asked:
    request: str
    lang: str
    value: str
    route: Route
    leaves: tuple[str, ...]
    skills: Mapping[str, str]
    others: Mapping[str, str]


@dataclass(frozen=True)
class Measure:
    is_done: bool
    planner_turns: int
    steps: int
    seconds: float
    naming_turns: int = 0            # in the background, after the task ended


@dataclass(frozen=True)
class Condition:
    name: str
    has_other_words: bool = False
    has_other_value: bool = False
    is_changed: bool = False
    may_miss: bool = False           # what was learned names a control that may be gone by now


@dataclass(frozen=True)
class Comparison:
    task: str
    condition: Condition
    without: Measure
    learned: Measure

    @property
    def saved_seconds(self) -> float:
        """The simulated time that learning took off the task, below zero when it added some."""
        return self.without.seconds - self.learned.seconds
