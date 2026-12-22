from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace

from ..appnotes import store as rules
from ..appnotes.schema import belongs_to
from . import store
from .schema import App, World
from .share import over
from .shipped import shipped, skills_of


def load() -> World:
    """What is known here: what the person's file holds, over what came with the app.

    Raises:
        PermissionError: The caller is a model or an external tool.
    """
    mine = store.load()

    return over(mine, _offered(mine, shipped()))[0]


def update(change: Callable[[World], World]) -> World:
    """Change what is known, and return what the person's file holds since.

    Raises:
        OSError: The file is unsafe or another process holds it.
        PermissionError: The caller is a model or an external tool.
        ValueError: What the person knows would be too large to store.
    """
    return store.update(lambda mine: changed(mine, _offered(mine, shipped()), change))


def changed(mine: World, base: World, change: Callable[[World], World]) -> World:
    """What the person's file holds after a change to what is known.

    A shipped skill that the change scores, repairs, removes or uses in a request moves to the file with its requests,
    and is not offered again whatever happens to it there. Any other stays out of the file.
    """
    before, names = over(mine, base)
    after = change(before)

    moved = {name for request in {*before.requests} ^ {*after.requests} for name in skills_of(request)}
    moved |= {name for name, skill in before.skills.items() if after.skills.get(name) != skill}
    idle = set(names.values()) - moved

    skills = {name: skill for name, skill in after.skills.items() if name in mine.skills or name not in idle}
    requests = tuple(replace(request, is_shipped=False) for request in after.requests
                     if not request.is_shipped or idle.isdisjoint(skills_of(request)))
    apps = _own_maps(mine, base, replace(after, skills=skills))
    taken = (name for name, here in names.items() if here in moved)

    return World(apps, skills, requests, (*mine.taken, *taken))


def _offered(mine: World, base: World) -> World:
    """What came with the app, without the skills this person's file decides about since and those of an app they
    have a rule for: no planner would read the rule before such a skill runs."""
    if not base.skills:
        return base

    try:
        notes = rules.load()
    except OSError:                          # with rules that cannot be read, any skill could break one
        return World()

    ruled = {app.bundle for app in base.apps.values() if any(belongs_to(note, app.bundle, app.name) for note in notes)}
    skills = {name: skill for name, skill in base.skills.items() if name not in mine.taken and skill.app not in ruled}

    return replace(base, skills=skills, requests=tuple(
        request for request in base.requests if set(skills_of(request)) <= skills.keys()))


def _own_maps(mine: World, base: World, after: World) -> dict[str, App]:
    """The maps of the apps without what came with the app, and with the name of each app that a skill needs."""
    maps: dict[str, App] = {}
    for bundle, app in after.apps.items():
        known, given = mine.apps.get(bundle, App(bundle, "")), base.apps.get(bundle, App(bundle, ""))
        maps[bundle] = replace(app, effects=_own_entries(app.effects, known.effects, given.effects),
                               commands=_own_entries(app.commands, known.commands, given.commands))

    needed = mine.apps.keys() | {skill.app for skill in after.skills.values()} | after.apps.keys() - base.apps.keys()
    return {bundle: app for bundle, app in maps.items() if bundle in needed or app.effects or app.commands}


def _own_entries[Shown](entries: Mapping[str, Shown], known: Mapping[str, Shown],
                        given: Mapping[str, Shown]) -> dict[str, Shown]:
    return {name: shown for name, shown in entries.items() if name in known or given.get(name) != shown}
