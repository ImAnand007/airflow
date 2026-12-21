from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import replace

from ..actions import Action
from ..grounding import words
from ..safety import classify
from ..snapshot import Element, Snapshot
from .asking import template_of, with_request
from .controls import CONTENT_KINDS
from .limits import MAX_STEPS
from .parameters import arguments_for, contents, expected, generalized, mentions, named_values, unused
from .parts import Part, split
from .schema import App, Episode, Performed, Skill, World

MAX_NAMED_STEPS = 3                          # steps whose control or key makes up the name a skill has at first
MAX_NAME_CHARACTERS = 60


def learn(world: World, episode: Episode) -> tuple[World, tuple[Skill, ...]]:
    """Keep what a finished task teaches: a skill for each app it worked in, what each step brought up, and
    the request itself when everything it needs was in the user's words.

    Args:
        world: What is known so far.
        episode: The task as it was asked and carried out.

    Returns:
        The new world, and the skills that were not in it before.
    """
    steps = [step for step in episode.steps if step is not None]
    private = frozenset(value for step in steps for value, _ in contents(step.action))
    usable = [step for step in steps if _is_usable(step, private)]
    skills, lines = dict(world.skills), []
    for part in split(episode, world.skills):
        is_whole = all(step in usable for step in part.steps) and len(part.steps) <= MAX_STEPS
        lines.append(part.line or (_learned(skills, part, private) if is_whole else None))

    request = template_of(episode, lines, skills)
    requests = world.requests if request is None else with_request(world.requests, request)
    created = tuple(skill for name, skill in skills.items() if name not in world.skills)

    return World(_with_effects(world.apps, usable, private), skills, requests), created


def _is_usable(step: Performed, private: Collection[str]) -> bool:
    """Whether a step may be stored: harmless by itself, in a known app, and with nothing of the user in its control."""
    action = step.action
    is_literal = action.kind not in CONTENT_KINDS
    if not step.app or action.verb == "run" or "{" in f"{action.text}{action.label}":
        return False
    if is_literal and mentions(action.label, private):
        return False
    if action.verb == "save":                # the file is there by now, so it would always read as an overwrite
        return True

    control = Element(1, "", action.kind, action.label, focused=True)
    screen = Snapshot({"bundle_id": step.app, "name": step.app_name}, elements=[control] if action.kind else [])
    target = 1 if action.kind and action.verb != "key" else None

    return classify(replace(action, target=target, kind="", label=""), screen) is None


def _learned(skills: dict[str, Skill], part: Part, private: Collection[str]) -> Action:
    """The line that runs these steps again, with their skill added to `skills` or its record improved."""
    actions = tuple(step.action for step in part.steps)
    for skill in skills.values():
        arguments = arguments_for(skill, actions) if skill.app == part.app else None
        if arguments is not None:
            seen = expected(part.steps[-1].appeared, dict(zip(arguments, skill.parameters, strict=True)), private)
            is_kept = skill.is_trusted or seen == skill.expects
            skills[skill.name] = skill.scored(True) if is_kept else replace(skill, expects=seen, wins=1, losses=0)
            return Action("run", text=skill.name, arguments=arguments)

    names = named_values(actions)
    steps = tuple(generalized(action, names) for action in actions)
    name = _first_name(part.steps[0].app_name, steps, skills)
    skills[name] = Skill(name, part.app, steps, tuple(names.values()), wins=1,
                         expects=expected(part.steps[-1].appeared, names, private))

    return Action("run", text=name, arguments=tuple(names))


def _first_name(app_name: str, steps: Iterable[Action], taken: Collection[str]) -> str:
    said = [step.label if step.kind not in CONTENT_KINDS and step.label else f"{step.verb} {step.text or ''}"
            for step in steps]
    name = words(" ".join([app_name, *said[:MAX_NAMED_STEPS]]))[:MAX_NAME_CHARACTERS].strip()

    return unused(name, taken)


def _with_effects(apps: Mapping[str, App], steps: Iterable[Performed], private: Collection[str]) -> dict[str, App]:
    """The apps with the controls each step brought up, the latest step last."""
    known = dict(apps)
    for step in steps:
        app = known.get(step.app) or App(step.app, step.app_name)
        effects, controls = dict(app.effects), expected(step.appeared, {}, private)
        if controls and step.action.verb != "open_app":
            line = generalized(step.action, named_values([step.action])).line()
            effects.pop(line, None)
            effects[line] = controls
        known[step.app] = replace(app, name=step.app_name or app.name, effects=effects)

    return known
