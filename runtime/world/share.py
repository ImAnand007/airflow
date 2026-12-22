from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import replace

from ..actions import Action
from ..lang import fold
from .evidence import is_opposite
from .fields import fill, fill_text
from .impersonal import impersonal
from .limits import MAX_REQUESTS, MAX_SKILLS, MAX_SKILLS_PER_APP
from .parameters import arguments_for, placeholder, unused
from .phrasing import example_of
from .requests import is_same_place
from .schema import App, Request, Skill, World
from .wording import captured_alike


def exported(world: World, bundle: str | None = None, private: Collection[str] = ()) -> World:
    """What of a world is worth giving to another person: the skills that worked, the requests that need no other
    and the maps of the apps.

    Args:
        world: What has been learned.
        bundle: The only app to share, or None for all.
        private: What is known about the person who shares: nothing that says any of it leaves.
    """
    skills = {name: skill for name, skill in world.skills.items()
              if skill.wins and skill.is_proven and bundle in (None, skill.app)}
    apps = {known: app for known, app in world.apps.items() if bundle in (None, known)}
    requests = tuple(request for request in world.requests
                     if bundle is None or any(line.text in skills for line in request.lines))

    return impersonal(World(apps, skills, requests), private)


def merged(mine: World, theirs: World) -> World:
    """What one person knows with what another one shares added to it. All that was known stays as it was.

    Their skill that takes the same steps as a known one is that one, and a different one with a taken name gets a
    number. What does not fit, or would make a known request ambiguous, is left out.
    """
    offered = impersonal(theirs)
    skills, lines = _with_skills(mine.skills, offered.skills.values(), _has_room)
    aimed = [_aimed(request, offered.skills, lines) for request in offered.requests
             if all(line.verb == "open_app" or line.text in lines for line in request.lines)]
    news = [request for request in aimed if not any(_is_clash(request, known, skills) for known in mine.requests)]

    return replace(mine, apps=_with_maps(mine.apps, offered.apps), skills=skills,
                   requests=(*mine.requests, *news[:MAX_REQUESTS - len(mine.requests)]))


def over(mine: World, shipped: World) -> tuple[World, dict[str, str]]:
    """What a person knows with what came with the app added to it, and the name each shipped skill has there.

    Skills are told apart as in `merged`. Nothing is left out: what is shipped does not count in the limits of the
    person, and `match.py` hears their requests first.
    """
    skills, lines = _with_skills(mine.skills, shipped.skills.values(), lambda known, app: True)
    requests = (_aimed(request, shipped.skills, lines) for request in shipped.requests)
    world = replace(mine, apps=_with_maps(mine.apps, shipped.apps), skills=skills, requests=(*mine.requests, *requests))

    return world, {name: line.text or "" for name, line in lines.items()}


def bundle_of(app: str, world: World) -> str:
    """The bundle id of a known app by that id or by its name.

    Raises:
        ValueError: Not exactly one app is known by it.
    """
    found = [known.bundle for known in world.apps.values() if fold(app) in (fold(known.bundle), fold(known.name))]
    if len(found) != 1:
        raise ValueError(f"{len(found)} known apps are called {app}; name one by its bundle id")

    return found[0]


def _with_skills(known: Mapping[str, Skill], offered: Iterable[Skill],
                 has_room: Callable[[Mapping[str, Skill], str], bool]) -> tuple[dict[str, Skill], dict[str, Action]]:
    """The skills with those that are new and fit, and the line that runs each offered one by the name it has here."""
    skills, lines = dict(known), {}
    for skill in offered:
        line = _same_as(skill, known.values())
        if line is None and has_room(skills, skill.app):
            name = unused(skill.name, skills)
            skills[name] = replace(skill, name=name)
            line = Action("run", text=name, arguments=tuple(map(placeholder, skill.parameters)))
        if line is not None:
            lines[skill.name] = line

    return skills, lines


def _same_as(skill: Skill, known: Iterable[Skill]) -> Action | None:
    """The line that does the same as a skill with a known one, its values under the names this skill has for them."""
    places = set(map(placeholder, skill.parameters))
    for one in known:
        arguments = arguments_for(one, skill.steps) if one.app == skill.app else None
        if arguments is None or set(arguments) != places:
            continue
        spelled = dict(zip(one.parameters, arguments, strict=True))
        if not is_opposite([fill_text(entry, spelled) for entry in one.expects], skill.expects):
            return Action("run", text=one.name, arguments=arguments)

    return None


def _has_room(skills: Mapping[str, Skill], app: str) -> bool:
    in_the_app = sum(known.app == app for known in skills.values())

    return len(skills) < MAX_SKILLS and in_the_app < MAX_SKILLS_PER_APP


def _aimed(request: Request, offered: Mapping[str, Skill], lines: Mapping[str, Action]) -> Request:
    """A request with the names its skills have here, and their values where those skills take them."""
    def aimed(line: Action) -> Action:
        if line.verb != "run":
            return line
        values = dict(zip(offered[line.text].parameters, line.arguments, strict=True))
        return replace(fill(lines[line.text], values), text=lines[line.text].text)

    return replace(request, lines=tuple(map(aimed, request.lines)))


def _is_clash(one: Request, other: Request, skills: Mapping[str, Skill]) -> bool:
    """Whether one sentence can ask for both requests, which would leave neither of them known."""
    if one.lang != other.lang or not is_same_place(one, other, skills):
        return False

    return any(captured_alike(ask, example_of(said), one.lang) is not None
               for ask, said in ((one.ask, other.ask), (other.ask, one.ask)))


def _with_maps(mine: Mapping[str, App], theirs: Mapping[str, App]) -> dict[str, App]:
    return {**mine, **{bundle: _joined(mine.get(bundle, App(bundle, "")), app) for bundle, app in theirs.items()}}


def _joined(mine: App, theirs: App) -> App:
    """The map of an app with what another one adds, each in the place where a full map keeps what is mine."""
    effects = {line: shown for line, shown in theirs.effects.items() if line not in mine.effects}
    commands = {label: shortcut for label, shortcut in theirs.commands.items() if label not in mine.commands}

    return App(mine.bundle, mine.name or theirs.name, {**effects, **mine.effects}, {**mine.commands, **commands})
