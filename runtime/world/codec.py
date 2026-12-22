from __future__ import annotations

from collections.abc import Callable, Iterable

from ..actions import Action
from . import limits
from .fields import (
    PLACEHOLDER, read_action, read_control, read_count, read_expected, read_fields, read_list, read_name, read_pairs,
    read_parameter, read_text, require_declared,
)
from .schema import App, Request, Skill, World

VERSION = 1
SECTIONS = {"version", "skills", "requests", "apps", "taken"}
SKILL_FIELDS = {"app", "does", "parameters", "steps", "expects", "wins", "losses", "trial"}
REQUEST_FIELDS = {"ask", "lang", "lines", "wins"}
APP_FIELDS = {"name", "effects", "commands"}
REQUEST_VERBS = {"run", "open_app"}


def encode(world: World) -> dict[str, object]:
    """The world as plain lists and dicts, every action as the line a person can read and edit."""
    return {
        "version": VERSION,
        "skills": {name: _filled({"app": skill.app, "does": skill.does, "parameters": list(skill.parameters),
                                  "steps": _lines(skill.steps), "expects": list(skill.expects),
                                  "wins": skill.wins, "losses": skill.losses, "trial": skill.is_on_trial})
                   for name, skill in world.skills.items()},
        "requests": [_filled({"ask": request.ask, "lang": request.lang, "lines": _lines(request.lines),
                              "wins": request.wins})
                     for request in world.requests],
        "apps": {bundle: _filled({"name": app.name,
                                  "effects": {line: list(controls) for line, controls in app.effects.items()},
                                  "commands": app.commands})
                 for bundle, app in world.apps.items()},
        **({"taken": list(world.taken)} if world.taken else {}),
    }


def decode(document: object) -> tuple[World, bool]:
    """The world of a document, within its limits, and whether every entry in it was valid.

    A skill that failed on trial is dropped, with the requests that need it, as one over the limits is.
    An invalid skill, request, effect or command is left out and the rest is kept. A skill with one invalid
    step is left out whole, because its other steps would act on a screen they were not learned on.

    Raises:
        ValueError: The document is not a world of this version.
    """
    fields = read_fields(document, SECTIONS)
    if fields.get("version", VERSION) != VERSION:
        raise ValueError("unknown world version")

    rejected: list[object] = []
    written = {skill.name: skill for skill in _valid(read_pairs(fields, "skills"), _skill, rejected)}
    requests = _valid(read_list(fields, "requests"), lambda raw: _request(raw, written), rejected)
    skills = _bounded([skill for skill in written.values() if not (skill.is_on_trial and skill.losses)])
    runnable = [request for request in requests if _can_run(request, skills)]
    apps = _valid(read_pairs(fields, "apps"), lambda pair: _app(pair, rejected), rejected)
    world = World({app.bundle: app for app in apps}, skills, tuple(_strongest(runnable, limits.MAX_REQUESTS)),
                  tuple(_valid(read_list(fields, "taken"), read_name, rejected)))

    return world, not rejected


def _lines(actions: Iterable[Action]) -> list[str]:
    return [action.line() for action in actions]


def _filled(entry: dict[str, object]) -> dict[str, object]:
    return {name: content for name, content in entry.items() if content}


def _valid[Raw, Parsed](entries: Iterable[Raw], parse: Callable[[Raw], Parsed], rejected: list[object]) -> list[Parsed]:
    kept: list[Parsed] = []
    for entry in entries:
        try:
            kept.append(parse(entry))
        except ValueError:
            rejected.append(entry)

    return kept


def _skill(pair: tuple[object, object]) -> Skill:
    fields = read_fields(pair[1], SKILL_FIELDS)
    skill = Skill(name=read_name(pair[0]), app=read_name(fields.get("app")), does=read_text(fields.get("does", "")),
                  steps=tuple(read_action(line) for line in read_list(fields, "steps")),
                  parameters=tuple(read_parameter(name) for name in read_list(fields, "parameters")),
                  expects=tuple(map(read_expected, read_list(fields, "expects")))[:limits.MAX_CONTROLS],
                  wins=read_count(fields, "wins"), losses=read_count(fields, "losses"),
                  is_on_trial=bool(fields.get("trial")))
    if not 0 < len(skill.steps) <= limits.MAX_STEPS or any(step.verb == "run" for step in skill.steps):
        raise ValueError("a skill needs a few steps, and none of them runs another skill")
    if len(set(skill.parameters)) < len(skill.parameters):
        raise ValueError("a skill names each parameter once")
    require_declared((*_lines(skill.steps), *skill.expects), set(skill.parameters))

    return skill


def _request(raw: object, skills: dict[str, Skill]) -> Request:
    fields = read_fields(raw, REQUEST_FIELDS)
    request = Request(ask=read_name(fields.get("ask")), lang=read_name(fields.get("lang")),
                      lines=tuple(read_action(line) for line in read_list(fields, "lines")),
                      wins=read_count(fields, "wins"))
    if not request.lines or any(line.verb not in REQUEST_VERBS for line in request.lines) \
            or not _can_run(request, skills):
        raise ValueError("a request runs known skills and opens apps, nothing else")
    require_declared(_lines(request.lines), set(PLACEHOLDER.findall(request.ask)))

    return request


def _app(pair: tuple[object, object], rejected: list[object]) -> App:
    fields = read_fields(pair[1], APP_FIELDS)
    effects = _valid(read_pairs(fields, "effects"), _effect, rejected)[-limits.MAX_EFFECTS_PER_APP:]
    commands = _valid(read_pairs(fields, "commands"), _command, rejected)[:limits.MAX_COMMANDS_PER_APP]

    return App(read_name(pair[0]), read_text(fields.get("name", "")), dict(effects), dict(commands))


def _effect(pair: tuple[object, object]) -> tuple[str, tuple[str, ...]]:
    line, controls = pair
    if not isinstance(controls, list):
        raise ValueError("an effect lists the controls it brought up")

    return read_action(line).line(), tuple(read_control(control) for control in controls)[:limits.MAX_CONTROLS]


def _command(pair: tuple[object, object]) -> tuple[str, str]:
    return read_name(pair[0]), read_name(pair[1])


def _can_run(request: Request, skills: dict[str, Skill]) -> bool:
    runs = [line for line in request.lines if line.verb == "run"]

    return all(line.text in skills and len(line.arguments) == len(skills[line.text].parameters) for line in runs)


def _bounded(skills: list[Skill]) -> dict[str, Skill]:
    kept = {skill.name for app in {skill.app for skill in skills}
            for skill in _strongest([one for one in skills if one.app == app], limits.MAX_SKILLS_PER_APP)}

    return {skill.name: skill for skill in _strongest([one for one in skills if one.name in kept], limits.MAX_SKILLS)}


def _strength(entry: Skill | Request) -> int:
    return entry.wins - 2 * entry.losses if isinstance(entry, Skill) else entry.wins


def _strongest[Scored: (Skill, Request)](entries: list[Scored], limit: int) -> list[Scored]:
    excess = max(len(entries) - limit, 0)
    by_record = sorted(range(len(entries) - 1), key=lambda place: _strength(entries[place]))
    dropped = set(by_record[:excess])                # never the last one, or a full store could learn nothing new

    return [entry for place, entry in enumerate(entries) if place not in dropped]
