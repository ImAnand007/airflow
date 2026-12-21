from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import takewhile

from ..actions import Action
from ..snapshot import Snapshot
from .controls import CHANGES_APP, has_text, resolve
from .detours import commits_twice
from .evidence import expected
from .fields import PLACEHOLDER, fill
from .parameters import TEXT_NAMES, placeholder
from .program import Halted
from .record import Trace
from .schema import App, Performed, Skill, World

NAME = "again"
NOT_READY = "the screen is not where the last item began; nothing ran"


@dataclass(frozen=True)
class Repetition:
    item: tuple[Performed, ...]              # the steps that did the last item
    line: Action                             # the `run` line that does it with the new values
    world: World                             # the skill that line names, and nothing else


@dataclass(frozen=True)
class _Change:
    old: re.Pattern[str]                     # one group for each old value, longer ones first
    new: dict[str, str]                      # the new value of each group


def repetition(line: Action, trace: Trace, screen: Snapshot) -> Repetition:
    """The last item of a task as a skill that takes the values an `again` line changes.

    Args:
        line: The `again` line, with its pairs of values.
        trace: What the task did so far.
        screen: The screen the next item has to begin on.

    Raises:
        Halted: The steps of the item cannot be told apart, or cannot run again by themselves.
    """
    change = _change_of(line.arguments)
    item = _last_item(change, trace, screen)
    if len({step.app for step in item}) > 1:
        raise Halted("the last item goes through more than one app; nothing ran")
    if commits_twice(item):
        raise Halted("where the last item begins is not clear; nothing ran")

    marked = [_marked(step, change) for step in item]
    skill = Skill(NAME, item[0].app, tuple(step.action for step in marked), tuple(change.new),
                  expects=expected(marked, {placeholder(name): name for name in change.new}, ()))
    effects = {step.action.line(): expected([replace(step, state="")], {}, ()) for step in marked}
    world = World({skill.app: App(skill.app, item[0].app_name, effects)}, {NAME: skill})

    return Repetition(item, Action("run", text=NAME, arguments=tuple(change.new.values())), world)


def _change_of(pairs: Sequence[str]) -> _Change:
    olds = {f"value_{number}": old for number, old in enumerate(pairs[::2])}
    longest_first = sorted(olds, key=lambda name: -len(olds[name]))
    groups = "|".join(f"(?P<{name}>{re.escape(olds[name])})" for name in longest_first)

    return _Change(re.compile(rf"(?<!\w)(?:{groups})(?!\w)", re.IGNORECASE), dict(zip(olds, pairs[1::2], strict=True)))


def _last_item(change: _Change, trace: Trace, screen: Snapshot) -> tuple[Performed, ...]:
    """The latest steps that used every old value. They do not reach over a step that could not be kept."""
    recent = tuple(takewhile(lambda step: step is not None, reversed(trace.steps)))[::-1]
    if _uses_all(recent, change):
        return tuple(step for step in recent[_beginning(recent, change, screen):] if not step.is_aside)

    item = next((item for item in reversed(trace.items) if _uses_all(item, change)), None)
    if item is None:
        raise Halted("no steps of this task that can run again used every old value; nothing ran")
    if not _can_begin(_marked(item[0], change), change, screen):
        raise Halted(NOT_READY)

    return item


def _beginning(steps: Sequence[Performed], change: _Change, screen: Snapshot) -> int:
    """The place of the latest step an item can begin with on this screen.

    That is the first one that uses a value or, when the screen is not ready for it, the closest one before
    it that brought something up: what led there before is not a part of the item.
    """
    first = next(place for place, step in enumerate(steps) if _places(step, change))
    for place in range(first, -1, -1):
        leads_on = place == first or steps[place].appeared or steps[place].action.verb in CHANGES_APP
        if leads_on and _can_begin(_marked(steps[place], change), change, screen):
            return place

    raise Halted(NOT_READY)


def _can_begin(step: Performed, change: _Change, screen: Snapshot) -> bool:
    """Whether a step can run now. A field that still holds a text belongs to the item before."""
    if step.action.verb in CHANGES_APP:
        return True
    action = fill(step.action, change.new)
    is_ready = (screen.app or {}).get("bundle_id") == step.app and resolve(action, screen) is not None

    return is_ready and not has_text(action, screen)


def _uses_all(steps: Sequence[Performed], change: _Change) -> bool:
    return change.new.keys() <= {name for step in steps for name in _places(step, change)}


def _places(step: Performed, change: _Change) -> set[str]:
    marked = _marked(step, change).action

    return change.new.keys() & set(PLACEHOLDER.findall(f"{marked.label} {marked.text}"))


def _marked(step: Performed, change: _Change) -> Performed:
    """The step with the place of a parameter wherever an old value stands as whole words."""
    def mark(text: str) -> str:
        return change.old.sub(lambda found: placeholder(str(found.lastgroup)), text)

    action = step.action
    text = mark(action.text) if action.text and action.verb in TEXT_NAMES else action.text
    controls = (control.partition(" ") for control in step.appeared)
    appeared = tuple(f"{kind} {mark(name)}" for kind, _, name in controls)

    return replace(step, action=replace(action, label=mark(action.label), text=text, raw=""), appeared=appeared)
