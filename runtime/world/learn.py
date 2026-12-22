from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import takewhile

from ..actions import Action
from ..browserread import is_browser_bundle
from ..grounding import words
from .asking import template_of
from .controls import foreseen_risk
from .detours import is_decided, loses_work, repeated, repeats_work, straightened
from .evidence import expected, is_opposite, narrowed
from .limits import MAX_STEPS
from .parameters import (
    arguments_for, as_effect, contents, generalized, is_named_by_content, named_values, names_in, quoted, unused,
)
from .parts import Part, split
from .privacy import mentions
from .repair import repaired
from .requests import still_right, with_request
from .said import said_values
from .schema import App, Episode, Performed, Skill, World

MAX_NAMED_STEPS = 3                          # steps whose control or key makes up the name a skill has at first
MAX_NAME_CHARACTERS = 60
MIN_STEPS_BEFORE_A_GAP = 2                   # fewer are not worth a skill when the rest is not known


@dataclass(frozen=True)
class _Values:
    said: frozenset[str]                     # names of controls that the user said as values
    private: frozenset[str]                  # every value of the user in the task


def learn(world: World, episode: Episode) -> tuple[World, tuple[Skill, ...]]:
    """Keep what a finished task teaches: a skill for each app it worked in, what each step brought up, and
    the request itself when its words say everything that was done.

    Args:
        world: What is known so far.
        episode: The task as it was asked and carried out.

    Returns:
        The new world, and the skills that were not in it before or were on trial there.
    """
    steps, values = _taken(episode)
    skills, task = _mended(world, episode, values)
    lines = [_line_for(part, skills, values) for part in _parts(task, skills)]

    is_unclear = repeats_work(steps) or loses_work(steps, episode.request)
    request = None if is_unclear or not episode.is_whole else template_of(episode, lines, skills)
    requests = still_right(world.requests, episode, lines) if episode.is_whole else world.requests
    if request is not None:
        requests = with_request(requests, request, skills)

    known = {name for name, skill in world.skills.items() if not skill.is_on_trial}
    created = tuple(skill for name, skill in skills.items() if name not in known and not skill.is_on_trial)

    return World(_with_effects(world.apps, steps, values), skills, requests), created


def learn_from_failure(world: World, episode: Episode) -> World:
    """Keep what a task that did not do what was asked still teaches: what each step brought up in its app, and the
    steps that were seen to work, as skills on trial. The request is only read to tell what in them is the user's."""
    steps, values = _taken(episode)
    skills = _with_trials(world.skills, episode, values)
    apps, used = _with_effects(world.apps, steps, values), {skill.app for skill in skills.values()}
    kept = {bundle: app for bundle, app in apps.items() if app.effects or bundle in world.apps or bundle in used}

    return replace(world, apps=kept, skills=skills)


def _taken(episode: Episode) -> tuple[list[Performed], _Values]:
    """The steps of a task that can be found again, and what in it is the user's."""
    steps = [step for step in episode.steps if step is not None]
    said = said_values(episode).union(episode.values)
    owned = [value for step in steps for value, _ in contents(step.action, said)]
    said = said.union(name for step in steps if (name := quoted(step.action.label)) in owned)

    return steps, _Values(said, frozenset([*episode.private, *episode.values, *owned]))


def _mended(world: World, episode: Episode, values: _Values) -> tuple[dict[str, Skill], Episode]:
    """The skills with the one that failed repaired, and the task as that skill does it from now on."""
    steps = tuple(step if step is not None and _is_usable(step, values) else None for step in episode.steps)
    repair = repaired(world, replace(episode, steps=steps, private=tuple(values.private)), values.said)
    if repair is None:
        return dict(world.skills), episode

    start = episode.broken[0]
    done = (*episode.steps[:start], *repair.steps, *episode.steps[start + repair.taken:])

    return {**world.skills, repair.skill.name: repair.skill}, replace(episode, steps=done)


def _parts(episode: Episode, skills: Mapping[str, Skill]) -> list[Part]:
    own = tuple(step for step in episode.steps if step is None or not step.is_aside)

    return split(replace(episode, steps=own), skills)


def _with_trials(known: Mapping[str, Skill], episode: Episode, values: _Values) -> dict[str, Skill]:
    """The skills with one on trial for the first steps taken in each app, up to the last that was seen to work.

    A step that the task took again ends them, as one that may not be stored does: it is not known which time was
    right. One that is known stays as it was.
    """
    skills = dict(known)
    again = repeated([step for step in episode.steps if step is not None])
    for part in _parts(episode, skills):
        clean = takewhile(lambda step: step is not None and step not in again and _is_usable(step, values), part.steps)
        steps = straightened(_seen_to_work(tuple(clean), values))
        if MIN_STEPS_BEFORE_A_GAP <= len(steps) <= MAX_STEPS:
            _learned(skills, steps, values)

    trials = {name: replace(skill, wins=0, is_on_trial=True) for name, skill in skills.items() if name not in known}
    return {**trials, **known}               # first, so that a full store drops them before a skill that worked


def _seen_to_work(steps: tuple[Performed, ...], values: _Values) -> tuple[Performed, ...]:
    """The steps up to the last one whose own effect was seen."""
    while steps:
        names = named_values((step.action for step in steps), values.said)
        if expected(steps[-1:], names, values.private):
            break
        steps = steps[:-1]

    return steps


def _line_for(part: Part, skills: dict[str, Skill], values: _Values) -> Action | None:
    """The line that does this part again, or None when a step of it cannot be; `skills` gets what it taught."""
    if part.line is not None:
        _refine(skills, part, values)
        return part.line

    clean = tuple(takewhile(lambda step: step is not None and _is_usable(step, values), part.steps))
    steps, is_whole = straightened(clean), len(clean) == len(part.steps)
    is_worth_it = 0 < len(steps) <= MAX_STEPS and (is_whole or len(steps) >= MIN_STEPS_BEFORE_A_GAP)
    line = _learned(skills, steps, values) if is_worth_it and is_decided(steps) else None

    return line if is_whole else None


def _is_usable(step: Performed, values: _Values) -> bool:
    """Whether a step may be stored: harmless by itself, in a known app, and with nothing of the user in its control."""
    action = step.action
    is_literal = not is_named_by_content(action) and action.label not in values.said
    if not step.app or action.verb == "run" or "{" in f"{action.text}{action.label}":
        return False
    name = quoted(action.label)
    if is_literal and mentions(action.label.replace(name, "") if name in values.said else action.label, values.private):
        return False
    if action.verb == "save":                # the file is there by now, so it would always read as an overwrite
        return True

    return foreseen_risk(action, {"bundle_id": step.app, "name": step.app_name}) is None


def _refine(skills: dict[str, Skill], part: Part, values: _Values) -> None:
    """Take out of what a skill expects the controls that did not come up when it ran this time."""
    if part.line.verb != "run" or not part.steps[-1].appeared:
        return

    skill = skills[part.line.text or ""]
    names = dict(zip(part.line.arguments, skill.parameters, strict=True))
    seen = expected(part.steps, names, values.private)
    if is_opposite(skill.expects, seen):
        return

    skills[skill.name] = replace(skill, expects=narrowed(skill.expects, seen))


def _learned(skills: dict[str, Skill], steps: tuple[Performed, ...], values: _Values) -> Action:
    """The line that runs these steps again, with their skill added to `skills` or its record improved."""
    actions = tuple(step.action for step in steps)
    names = named_values(actions, values.said)
    for skill in skills.values():
        arguments = arguments_for(skill, actions) if skill.app == steps[0].app else None
        places = None if arguments is None else names_in(skill, arguments, names)
        if places is None:
            continue
        seen = expected(steps, places, values.private)
        if not is_opposite(skill.expects, seen):
            came_up = seen if steps[-1].appeared else (*seen, *skill.expects)      # not read is not missing
            skills[skill.name] = _improved(skill, came_up)
            return Action("run", text=skill.name, arguments=arguments)

    name = unused(_first_name(steps, names), skills)
    skills[name] = Skill(name, steps[0].app, tuple(generalized(action, names) for action in actions),
                         tuple(dict.fromkeys(names.values())), wins=1, expects=expected(steps, names, values.private))
    first = {name: value for value, name in reversed(names.items())}

    return Action("run", text=name, arguments=tuple(first[name] for name in dict.fromkeys(names.values())))


def _improved(skill: Skill, seen: tuple[str, ...]) -> Skill:
    """A skill that worked again: one on trial starts over with what was seen now, and one that is not trusted does
    when it had expected the wrong thing."""
    expects = narrowed(skill.expects, seen)
    if skill.is_on_trial or not skill.is_trusted and expects != skill.expects:
        return replace(skill, expects=seen, wins=1, losses=0, is_on_trial=False)

    return replace(skill.scored(True), expects=expects)


def _first_name(steps: Sequence[Performed], names: Mapping[str, str]) -> str:
    said = [steps[0].app_name]
    for step in steps[:MAX_NAMED_STEPS]:
        line = generalized(step.action, names)
        is_named = bool(line.label) and "{" not in line.label
        said += [line.label if is_named else f"{line.verb} {line.text or ''}", step.state]

    return words(" ".join(said))[:MAX_NAME_CHARACTERS].strip()


def _with_effects(apps: Mapping[str, App], steps: Iterable[Performed], values: _Values) -> dict[str, App]:
    """The apps with the controls each usable step brought up, the latest last. A page is not a part of its browser."""
    known = dict(apps)
    for step in (step for step in steps if _is_usable(step, values)):
        app = known.get(step.app) or App(step.app, step.app_name)
        effects, controls = dict(app.effects), expected([replace(step, state="")], {}, values.private)
        is_of_the_app = step.action.verb != "open_app" and step.action.label not in values.said
        if controls and is_of_the_app and not is_browser_bundle(step.app):
            line = as_effect(step.action).line()
            effects.pop(line, None)
            effects[line] = controls
        known[step.app] = replace(app, name=step.app_name or app.name, effects=effects)

    return known
