from __future__ import annotations

import os

import yaml

from .. import me
from ..recall import access
from ..recall.store import read_private, write_private
from . import store
from .limits import MAX_FILE_BYTES
from .schema import World
from .share import bundle_of, exported, merged

HEADER = """\
# What Freefall learned to do on another Mac, to import on yours. It is all here to read: nothing else is taken from it.
# skills: steps that worked, one action per line. {name} is a value taken from what you say.
# requests: the words that ask for them. apps: what each control brought up, and menu shortcuts.
"""


def write_shared(path: str, app: str | None = None) -> World:
    """Write what is worth sharing to a file and return it.

    Args:
        path: The file, which is replaced.
        app: The only app to share, by its name or its bundle id.

    Raises:
        OSError: The file or its folder is unsafe.
        PermissionError: The caller is a model or an external tool.
        ValueError: There is nothing to share, or the file is the one Freefall learns in.
    """
    access.require_trusted()
    target, world = _shared_file(path), store.load()
    shared = exported(world, None if app is None else bundle_of(app, world), tuple(me.profile().values()))
    if shared == World():
        raise ValueError("nothing that can be shared has been learned yet")

    write_private(target, store.serialized(shared, HEADER))

    return shared


def read_shared(path: str) -> World:
    """Add what a file shares to what is known and return what was new in it.

    Raises:
        OSError: The file is unsafe, missing or too large, or another process holds the stored world.
        PermissionError: The caller is a model or an external tool.
        ValueError: The file shares nothing, or what is known would be too large to store with it.
    """
    access.require_trusted()
    theirs = _read(_shared_file(path))
    known = store.load()

    return _news(known, store.update(lambda mine: merged(mine, theirs)))


def _read(target: str) -> World:
    payload = read_private(target, MAX_FILE_BYTES)
    try:
        theirs = World() if _has_references(payload) else store.parsed(payload)[0]
    except yaml.YAMLError:
        theirs = World()
    if theirs == World():
        raise ValueError("this file holds nothing that Freefall can learn")

    return theirs


def _has_references(payload: bytes) -> bool:
    """Whether a document repeats a part of itself by name: a small file could stand for one that takes hours."""
    events = yaml.parse(payload, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))

    return any(isinstance(event, yaml.AliasEvent) for event in events)


def _shared_file(path: str) -> str:
    target = os.path.abspath(os.path.expanduser(path))
    if target == os.path.abspath(store.location()):
        raise ValueError("this is the file Freefall learns in; choose another one")

    return target


def _news(known: World, learned: World) -> World:
    apps = {bundle: app for bundle, app in learned.apps.items() if known.apps.get(bundle) != app}
    skills = {name: skill for name, skill in learned.skills.items() if name not in known.skills}

    return World(apps, skills, tuple(request for request in learned.requests if request not in known.requests))
