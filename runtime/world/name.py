from __future__ import annotations

import os
import re
from collections.abc import Iterable, Iterator
from copy import copy
from dataclasses import dataclass, replace
from functools import cache
from typing import TYPE_CHECKING

import yaml

from ..actions import Action
from ..errors import BrainError
from ..intelligence.catalog import FAST
from ..lang import ROOT
from ..plandispatch import accepts_parameter
from .fields import PLACEHOLDER, fill, fill_text
from .schema import Skill, World

if TYPE_CHECKING:
    from ..providers.base import Brain
    from ..session_types import Report

PROMPT_FILE = os.path.join(ROOT, "data", "prompts", "world.yaml")
CHOICES = frozenset(("run", "done"))

_NAMED = re.compile(r"(?P<number>\d{1,3})[.)]? (?P<name>[^\W\d_][\w' -]{1,39}?) ?"
                    r"(?:\((?P<parameters>[^()]*)\))? ?: ?(?P<does>[^{}]{1,120})")
_PARAMETER = re.compile(r"[a-z][a-z0-9_]{0,23}")


@dataclass(frozen=True)
class Renamed:
    skill: str                               # the name it was learned under
    name: str
    parameters: tuple[str, ...]              # in the order of the skill's own
    does: str


@dataclass(frozen=True)
class _Question:
    prompt: str
    lang: str
    request: str
    note: str


@cache
def prompt(name: str) -> str:
    """One text of data/prompts/world.yaml, read once."""
    with open(PROMPT_FILE, encoding="utf-8") as stream:
        return str(yaml.safe_load(stream)[name]).strip()


def choose(brain: Brain, report: Report, catalog: str) -> Iterator[Action]:
    """The learned skills a planner picks for the whole request, streamed; nothing when they do not cover it,
    or when the planner takes no instructions but its own."""
    if not _takes_instructions(brain):
        return

    try:
        for action in _ask(brain, _Question("choose", report.lang, report.transcript, catalog)):
            if action.verb not in CHOICES:
                return
            yield action
    except BrainError:                       # the ordinary planner turn that follows reports what is wrong
        return


def name_skills(brain: Brain, request: str, lang: str, skills: tuple[Skill, ...]) -> tuple[Renamed, ...]:
    """Ask a copy of the planner for reusable names; a skill left out of the answer keeps the name it has.

    Only a `{parameter}` template of the request is sent: a stored name could repeat what a raw sentence says.
    """
    own = _innermost(brain)
    if not _takes_instructions(own):
        return ()

    own = copy(own)
    own.origin = None
    asked = request if PLACEHOLDER.search(request) else ""
    note = "\n\n".join(_described(number, skill) for number, skill in enumerate(skills, start=1))
    try:
        said = list(_ask(own, _Question("name", lang, asked, note)))
    except BrainError:
        return ()

    named = (_named(action.text or "", skills) for action in said if action.verb == "note")
    return tuple({change.skill: change for change in named if change is not None}.values())


def renamed(world: World, changes: Iterable[Renamed]) -> World:
    """The world with those skills under their new names, wherever they are mentioned."""
    for change in changes:
        skill = world.skills.get(change.skill)
        if skill is not None and len(skill.parameters) == len(change.parameters):
            world = _with_change(world, skill, change)

    return world


def _takes_instructions(brain: Brain) -> bool:
    """Whether a planner can answer another question than what to do on the screen."""
    planners = (brain, _innermost(brain))    # a wrapper may take what its planner does not, and the other way round

    return all(accepts_parameter(planner, name) for planner in planners for name in ("system", "notes"))


def _ask(brain: Brain, question: _Question) -> Iterator[Action]:
    effort = {"tier": FAST} if accepts_parameter(brain, "tier") else {}

    return brain.plan(question.lang, question.request, None, [], notes=[question.note],
                      system=prompt(question.prompt), **effort)


def _innermost(brain: Brain) -> Brain:
    # The wrappers of a live turn add their own text and write through to the planner they hold.
    while (held := vars(brain).get("_brain")) is not None:
        brain = held

    return brain


def _described(number: int, skill: Skill) -> str:
    head = f"{number} {skill.name}({', '.join(skill.parameters)})"
    return "\n".join([head, *(f"  {step.line()}" for step in skill.steps)])


def _named(line: str, skills: tuple[Skill, ...]) -> Renamed | None:
    match = _NAMED.fullmatch(" ".join(line.split())) if line.isprintable() else None
    if match is None or not 1 <= int(match["number"]) <= len(skills):
        return None

    skill = skills[int(match["number"]) - 1]
    parameters = tuple(re.findall(r"[^\s,{}]+", match["parameters"] or ""))
    is_complete = len(set(parameters)) == len(parameters) == len(skill.parameters)
    if not is_complete or not all(map(_PARAMETER.fullmatch, parameters)):
        return None

    return Renamed(skill.name, match["name"].lower(), parameters, match["does"])


def _with_change(world: World, skill: Skill, change: Renamed) -> World:
    others = {name: other for name, other in world.skills.items() if name != skill.name}
    name = skill.name if change.name in others else change.name
    requests = tuple(replace(request, lines=tuple(_aimed(line, skill.name, name) for line in request.lines))
                     for request in world.requests)

    return replace(world, skills={**others, name: _respelled(skill, name, change)}, requests=requests)


def _aimed(line: Action, old: str, new: str) -> Action:
    return replace(line, text=new, raw="") if line.verb == "run" and line.text == old else line


def _respelled(skill: Skill, name: str, change: Renamed) -> Skill:
    spelled = {old: "{" + new + "}" for old, new in zip(skill.parameters, change.parameters, strict=True)}

    return replace(skill, name=name, parameters=change.parameters, does=change.does,
                   steps=tuple(fill(step, spelled) for step in skill.steps),
                   expects=tuple(fill_text(control, spelled) for control in skill.expects))
