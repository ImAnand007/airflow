from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, replace
from itertools import takewhile

from ..actions import Action
from .detours import repeats_work, straightened
from .evidence import expected, narrowed, owed
from .limits import MAX_STEPS
from .parameters import arguments_for, generalized, named_values, names_in
from .requests import is_alone
from .said import is_said
from .schema import Episode, Performed, Skill, World


@dataclass(frozen=True)
class Repair:
    skill: Skill
    steps: tuple[Performed, ...]             # what the skill does now, as it was done this time
    taken: int                               # how many steps of the task they stand for


@dataclass(frozen=True)
class _Attempt:
    skill: Skill
    arguments: tuple[str, ...]
    done: int                                # the steps of the skill that ran before it stopped
    is_all: bool                             # the task was this skill and nothing else
    said: Collection[str]
    episode: Episode


def repaired(world: World, episode: Episode, said: Collection[str]) -> Repair | None:
    """The skill whose replay stopped, with the steps the planner took in place of its own from there on.

    Args:
        world: What is known so far.
        episode: A task that ended well, with a gap for each step that may not be stored.
        said: The names of controls that the user said as values.

    Returns:
        The repair, or None when no skill failed, it was on trial or the steps after it are not surely its rest.
    """
    line = episode.ran[-1] if episode.broken else None
    skill = world.skills.get(line.text or "") if line else None
    if skill is None or skill.is_on_trial or len(line.arguments) != len(skill.parameters):
        return None

    start, stop = episode.broken
    steps = tuple(takewhile(lambda step: _is_of(skill, step), episode.steps[start:]))
    is_all = (episode.is_whole and start + len(steps) == len(episode.steps)
              and is_alone(line, world.requests, episode))
    attempt = _Attempt(skill, line.arguments, stop - start, is_all, said, episode)
    if start and not attempt.done:           # it was started from a place it does not begin at
        return None

    shortest = max(attempt.done + 1, len(steps) if is_all else 0)
    found = (_ending(attempt, steps[:length]) for length in range(shortest, len(steps) + 1))

    return next((repair for repair in found if repair is not None), None)


def _is_of(skill: Skill, step: Performed | None) -> bool:
    return step is not None and step.app == skill.app and step.action.verb != "open_app"


def _ending(attempt: _Attempt, steps: tuple[Performed, ...]) -> Repair | None:
    """The repair with these steps, when they use the values of the skill, repeat nothing and end where it ended."""
    straight = straightened(steps)
    actions = tuple(step.action for step in straight)
    names = names_in(attempt.skill, attempt.arguments, named_values(actions, attempt.said))
    if names is None or repeats_work(straight) or len(straight) > MAX_STEPS:
        return None

    kept = attempt.skill.steps[:attempt.done]
    new = tuple(generalized(action, names) for action in actions[attempt.done:])
    skill = replace(attempt.skill, steps=(*kept, *new), wins=1, losses=0)      # its record was of the old steps
    if not new or skill.steps == attempt.skill.steps or arguments_for(skill, actions) != attempt.arguments:
        return None

    seen = expected(straight, names, attempt.episode.private)
    if not (_goes_on(attempt.skill, kept, new) and _is_the_rest(attempt, new, seen)):
        return None

    return Repair(replace(skill, expects=narrowed(skill.expects, seen) or seen), straight, len(steps))


def _goes_on(skill: Skill, kept: Sequence[Action], new: Sequence[Action]) -> bool:
    """Whether the new steps go on from the kept ones, and do not make up for one that did nothing this time or
    for a replay that began on another screen."""
    if not kept:
        return skill.steps[0] not in new
    is_state_unknown = owed(skill.expects, kept[-1:]) != owed(skill.expects, ())

    return new[0] != kept[-1] and not is_state_unknown


def _is_the_rest(attempt: _Attempt, new: Sequence[Action], seen: Iterable[str]) -> bool:
    """Whether there was nothing else to do, or the last step brought up what the skill is known by and the user
    named none of the others: a control that was asked for is another part of the request."""
    missing = owed(attempt.skill.expects, attempt.skill.steps[:attempt.done])
    is_seen = missing <= set(seen)
    if attempt.is_all:
        return is_seen
    is_asked_for = any(is_said(step.label, attempt.episode.request) for step in new[:-1])

    return bool(missing) and is_seen and not is_asked_for
