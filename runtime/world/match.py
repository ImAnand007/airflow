from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from functools import lru_cache

from ..actions import Action
from ..grounding import words as folded_words
from ..relevance.tokens import command_words, words
from ..snapshot import quote_field
from .fields import PLACEHOLDER
from .phrasing import captured
from .schema import App, Request, Skill, World

STEM_CHARACTERS = 4                          # joins the forms of one word: "create" and "creating"
MAX_NOTE_LINES = 30
MAX_STEPS_CHARACTERS = 200                   # of the steps that stand in for a missing description


def known(world: World, transcript: str, lang: str, bundle: str = "") -> tuple[Action, ...] | None:
    """The lines that carry out the whole sentence, when exactly one learned request says the same.

    Args:
        world: What has been learned.
        transcript: What the user said.
        lang: The language it was said in.
        bundle: The app in front. A request learned with its app in front is not known from another one,
            unless it names its app; "" when it is not known what is in front.

    Returns:
        The lines with the user's values in them, or None when the sentence is new, asks for anything
        more, can be read in two ways or needs a skill that is not trusted.
    """
    readings = set()
    for request in world.requests:
        values = captured(request.ask, transcript, lang) if request.lang == lang else None
        if values is not None and _can_run(request, world.skills) and _is_meant_here(request, world, bundle):
            readings.add(tuple(_filled(line, values) for line in _needed(request.lines, world.skills)))

    return readings.pop() if len(readings) == 1 else None


def relevant(world: World, transcript: str, bundle: str, limit: int = MAX_NOTE_LINES) -> tuple[Skill, ...]:
    """The trusted skills that share words with the sentence or act in the app in front, the best first."""
    said = {word[:STEM_CHARACTERS] for word in command_words(transcript)}
    asked: dict[str, set[str]] = {}
    for request in world.requests:
        for line in request.lines:
            asked.setdefault(line.text or "", set()).update(_stems(request.ask) & said)

    def rank(skill: Skill) -> tuple[int, bool, int, str]:
        shared = asked.get(skill.name, set()) | said & (_stems(skill.name) | _stems(skill.does))
        return -len(shared), skill.app != bundle, -skill.wins, skill.name

    ranked = sorted((rank(skill), skill.name) for skill in world.skills.values() if skill.is_trusted)
    chosen = [name for (shared, is_elsewhere, *_), name in ranked if shared or not is_elsewhere]

    return tuple(world.skills[name] for name in chosen[:limit])


def catalog(skills: tuple[Skill, ...], apps: Mapping[str, App]) -> str:
    """One line per skill: the `run` line that starts it, what it does and the app it acts in."""
    return "\n".join(_entry(skill, apps.get(skill.app)) for skill in skills)


def effects_note(app: App, limit: int = MAX_NOTE_LINES) -> str:
    """What the lines last used in an app brought up, one per line: `press button "New" -> button "Save"`."""
    latest = list(app.effects.items())[-limit:]

    return "\n".join(f"{line} -> {', '.join(controls)}" for line, controls in latest)


def _can_run(request: Request, skills: Mapping[str, Skill]) -> bool:
    return bool(request.lines) and all(line.verb == "open_app" or _is_runnable(line, skills.get(line.text or ""))
                                       for line in request.lines)


def _is_runnable(line: Action, skill: Skill | None) -> bool:
    if line.verb != "run" or skill is None:
        return False

    return skill.is_trusted and len(line.arguments) == len(skill.parameters)


def _is_meant_here(request: Request, world: World, bundle: str) -> bool:
    first = request.lines[0]
    if first.verb == "open_app" or not bundle:
        return True
    app = world.skills[first.text or ""].app
    name = folded_words(world.apps[app].name) if app in world.apps else ""

    return app == bundle or bool(name) and f" {name} " in f" {folded_words(request.ask)} "


def _needed(lines: tuple[Action, ...], skills: Mapping[str, Skill]) -> tuple[Action, ...]:
    """The lines without a first one that only opens the app of the skill after it, which that skill does."""
    opening, *others = lines
    is_implied = (opening.verb == "open_app" and bool(others) and others[0].verb == "run"
                  and skills[others[0].text or ""].app == opening.text)

    return tuple(others) if is_implied else lines


def _filled(line: Action, values: Mapping[str, str]) -> Action:
    def fill(text: str) -> str:
        return PLACEHOLDER.sub(lambda hole: values[hole[1]], text)

    return replace(line, text=fill(line.text or ""), arguments=tuple(map(fill, line.arguments)), raw="")


def _entry(skill: Skill, app: App | None) -> str:
    line = Action("run", text=skill.name, arguments=tuple("{" + name + "}" for name in skill.parameters)).line()
    does = quote_field(skill.does) or "; ".join(step.line() for step in skill.steps)[:MAX_STEPS_CHARACTERS]

    return f"{line}  {does} ({quote_field(app.name if app else skill.app)})"


@lru_cache(maxsize=4096)
def _stems(text: str) -> frozenset[str]:
    return frozenset(word[:STEM_CHARACTERS] for word in words(PLACEHOLDER.sub(" ", text)))
