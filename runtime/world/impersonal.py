from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import replace

from ..actions import Action, parse_line
from ..lang import available
from .controls import foreseen_risk
from .fields import PLACEHOLDER, split_state
from .parameters import is_named_by_content
from .privacy import is_content, mentions
from .said import is_said
from .schema import App, Request, Skill, World

# The verbs whose text is a word of the line, or the name of an app or of a skill. Any other text is the user's.
WORDED = frozenset(("key", "open_app", "run", "scroll", "select", "tab", "window"))

_HOME = re.compile(r"(?<!\w)~(?=[\\/\w])|[\\/](?:users|home)[\\/]", re.IGNORECASE)


def impersonal(world: World, private: Collection[str] = ()) -> World:
    """What of a world one person can give another: nothing in it is about a person, carries a risk by its words
    alone or has been counted yet.

    A skill or a request with anything else in it is left out whole, because the rest would do another thing.

    Args:
        world: What one of them knows.
        private: What is known about that person: a name, an address.
    """
    skills = {name: replace(skill, wins=0, losses=0) for name, skill in world.skills.items()
              if _is_plain_skill(skill, private)}
    requests = tuple(replace(request, wins=0) for request in world.requests
                     if _is_plain_request(request, private) and _is_carried_out_by(skills, request))
    used = {skill.app for skill in skills.values()}
    maps = [_plain_map(app, private) for app in world.apps.values() if not _is_personal(app.name, private)]
    apps = {app.bundle: app for app in maps if app.effects or app.commands or app.bundle in used}

    return World(apps, skills, requests)


def _is_plain_skill(skill: Skill, private: Collection[str]) -> bool:
    texts = (skill.name, skill.does, *skill.parameters)
    is_plain = _are_plain((*skill.steps, *map(_control, skill.expects)), private)

    return is_plain and not any(_is_personal(text, private) for text in texts) and not _is_risky(skill)


def _is_risky(skill: Skill) -> bool:
    return any(foreseen_risk(step, {"bundle_id": skill.app}) is not None for step in skill.steps)


def _is_plain_request(request: Request, private: Collection[str]) -> bool:
    is_content_said = is_content(request.ask) or _is_personal(request.ask, private)
    is_plain = _are_plain(request.lines, private) and _adds_nothing(request)

    return is_plain and not is_content_said and request.lang in available()


def _adds_nothing(request: Request) -> bool:
    """Whether every value has a place, alone or in words of the request around it: "Trip to {name}".

    A file could add an address around what the user says, and a skill that opens addresses would send it there.
    """
    values = [value for line in request.lines for value in line.arguments]

    return all(PLACEHOLDER.search(value) and is_said(value, request.ask) for value in values)


def _is_carried_out_by(skills: Mapping[str, Skill], request: Request) -> bool:
    return all(line.verb == "open_app" or line.text in skills for line in request.lines)


def _plain_map(app: App, private: Collection[str]) -> App:
    effects = {line: shown for line, shown in app.effects.items()
               if _are_plain((parse_line(line), *map(_control, shown)), private)}
    commands = {label: shortcut for label, shortcut in app.commands.items()
                if not is_content(label) and not _is_personal(f"{label} {shortcut}", private)}

    return replace(app, effects=effects, commands=commands)


def _are_plain(lines: Iterable[Action], private: Collection[str]) -> bool:
    return not any(_holds_content(line) or _is_personal(line.line(), private) for line in lines)


def _holds_content(line: Action) -> bool:
    """Whether something that belongs to the user stands in a line as it is, and not as the place of a parameter."""
    owned = [line.text] if line.text and line.verb not in WORDED else []
    if is_named_by_content(line):
        owned.append(line.label)
    if line.verb != "run":                   # the values of a request are compared with its words
        owned.extend(line.arguments)

    return not all(map(PLACEHOLDER.fullmatch, owned))


def _is_personal(text: str, private: Collection[str]) -> bool:
    bare = PLACEHOLDER.sub(" ", text)

    return bool(_HOME.search(bare)) or mentions(bare, private)


def _control(described: str) -> Action:
    return parse_line(f"press {split_state(described)[0]}")
