from __future__ import annotations

import re

from runtime.lang import available, fallbacks
from runtime.world.impersonal import impersonal
from runtime.world.match import known
from runtime.world.phrasing import example_of
from runtime.world.schema import Request, Skill, World
from runtime.world.shipped import read_shipped, skills_of

UNFIT = "it holds something of a person, or a step with a risk"

_LANGUAGE = re.compile(r"[a-z]{2,3}")
_VERSION = re.compile(r"\d+(\.\d+)*")


def problems(payload: bytes) -> list[str]:
    """Everything that keeps a file out of data/world, nothing when it may ship."""
    try:
        shipped = read_shipped(payload)
    except ValueError as error:
        return [str(error)]

    world = shipped.world
    found = [f"{name}: {flaw}" for name, flaw in flaws(world).items()]
    found += [f"{request.ask}: it is not understood, or asks for two things" for request in world.requests
              if not _is_heard(request, world)]
    if not shipped.is_whole:
        found.append("an entry cannot be read, is over a limit or is a request that does not run one skill")
    if not found and impersonal(world) != world:
        found.append("a request or a map holds something of a person, or an entry has a record of its runs")
    if not shipped.interfaces or not all(map(_LANGUAGE.fullmatch, shipped.interfaces)):
        found.append("`verified: interfaces` does not list the languages the app was in")
    if not _VERSION.fullmatch(shipped.macos):
        found.append("`verified: macos` is not a version")

    return found


def flaws(world: World) -> dict[str, str]:
    """Why each skill that may not ship may not, by its name."""
    plain = impersonal(world).skills
    reasons = {name: _flaw(skill, world) if name in plain else UNFIT for name, skill in world.skills.items()}

    return {name: reason for name, reason in reasons.items() if reason}


def _flaw(skill: Skill, world: World) -> str:
    if skill.is_on_trial:
        return "it is on trial"
    if not skill.does:
        return "it does not say what it does"
    if skill.app not in world.apps or not world.apps[skill.app].name:
        return "its app has no name"

    asked = {request.lang for request in world.requests if skill.name in skills_of(request)}
    missing = [lang for lang in fallbacks() if lang not in asked] if asked else []

    return f"it is not asked for in {', '.join(missing)}" if missing else ""


def _is_heard(request: Request, world: World) -> bool:
    """Whether its own words lead to a request, with its app in front."""
    if request.lang not in available():
        return False

    (name,) = skills_of(request)

    return known(world, example_of(request.ask), request.lang, world.skills[name].app) is not None
