from __future__ import annotations

import os
from dataclasses import dataclass, replace
from functools import lru_cache
from glob import glob

from .. import environment, preferences
from ..actions import parse_line
from ..host.locale import system_language_tags
from ..lang import ROOT
from . import codec, store
from .fields import PLACEHOLDER, read_fields, read_list, read_name, read_text, split_state
from .schema import App, Request, World
from .share import over

FOLDER = os.path.join(ROOT, "data", "world")


@dataclass(frozen=True)
class Shipped:
    world: World
    interfaces: tuple[str, ...]              # the languages its apps were in when every skill was seen to work
    macos: str                               # the version it was seen to work on
    is_whole: bool                           # every entry was read and fits in the limits


def shipped() -> World:
    """The skills that came with the app and can run on this Mac, none when they are switched off."""
    if not is_offered():
        return World()

    return in_folder(environment.variable("WORLD_BASE") or FOLDER, interface())


def is_offered() -> bool:
    """Whether the skills that came with the app are known: the person's saved choice, else the shipped setting
    (data/fast.yaml: world.bundled)."""
    from ..fast import config

    return preferences.shipped_skills(bool((config().get("world") or {}).get("bundled", False)))


def interface() -> str:
    """The language this Mac shows its apps in, "" when it does not tell: `FREEFALL_WORLD_INTERFACE` for one run,
    else the first of the system."""
    tag = environment.variable("WORLD_INTERFACE") or next(iter(system_language_tags()), "")

    return tag.partition("-")[0].lower()


@lru_cache(maxsize=1)
def in_folder(folder: str, language: str) -> World:
    """What the files of a folder know that can be found in apps in this language."""
    known = World()
    for path in sorted(glob(os.path.join(folder, "*.yaml"))):
        known, _ = over(known, _found_in(path, language))

    return known


def read_shipped(payload: bytes) -> Shipped:
    """A shipped file: a world, and where its skills were seen to work.

    Raises:
        ValueError: It is not one.
    """
    document, has_no_repeats = store.document_in(payload)
    if not isinstance(document, dict):
        raise ValueError("a shipped file holds named sections")

    verified = read_fields(document.get("verified") or {}, {"interfaces", "macos"})
    world, is_whole = codec.decode({name: section for name, section in document.items() if name != "verified"})
    requests = tuple(replace(request, is_shipped=True) for request in world.requests if len(skills_of(request)) == 1)
    has_all = all(len(document.get(section) or ()) == len(kept)
                  for section, kept in (("skills", world.skills), ("requests", requests)))

    return Shipped(replace(world, requests=requests), tuple(map(read_name, read_list(verified, "interfaces"))),
                   read_text(verified.get("macos", "")), is_whole and has_all and has_no_repeats)


def skills_of(request: Request) -> list[str]:
    """The names of the skills a request runs."""
    return [line.text or "" for line in request.lines if line.verb == "run"]


def _found_in(path: str, language: str) -> World:
    try:
        with open(path, "rb") as file:
            known = read_shipped(file.read())
    except (OSError, ValueError):            # the tests refuse such a file, so it was damaged since: it offers nothing
        return World()

    return known.world if language in known.interfaces else _without_labels(known.world)


def _without_labels(world: World) -> World:
    """What of a world does not depend on the language of its apps: the skills that name no control of theirs, as
    those made of shortcuts, with nothing to expect but the caller's values."""
    skills = {skill.name: replace(skill, expects=tuple(entry for entry in skill.expects if not _is_labelled(entry)))
              for skill in world.skills.values() if not any(_has_words(step.label) for step in skill.steps)}
    requests = tuple(request for request in world.requests if set(skills_of(request)) <= skills.keys())

    return World({bundle: App(bundle, app.name) for bundle, app in world.apps.items()}, skills, requests)


def _is_labelled(expected: str) -> bool:
    return _has_words(parse_line(f"press {split_state(expected)[0]}").label)


def _has_words(label: str) -> bool:
    return bool(PLACEHOLDER.sub("", label).strip())
