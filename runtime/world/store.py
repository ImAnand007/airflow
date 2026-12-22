from __future__ import annotations

import os
from collections.abc import Callable
from contextlib import suppress
from functools import lru_cache

import yaml

from .. import environment, support
from ..recall import access
from ..recall.store import check_folder, read_private, refuse_unsafe_file, resolve_target, write_private
from ..recall.transaction import exclusive
from . import codec, damaged
from .limits import MAX_FILE_BYTES
from .schema import World

FILE_NAME = "world.yaml"
ONE_LINE = 2**31 - 1
HEADER = """\
# What Freefall has learned to do on this Mac. You can edit or delete anything here.
# skills: steps that worked, one action per line. {name} is a value taken from what you say.
# trial: steps of a task that failed. They never run by themselves until a task that uses them ends well.
# requests: your words, and the skills that carry them out. apps: what each control brought up, and menu shortcuts.
# taken: skills that came with Freefall and are up to this file since they ran here. Without their entry, they are off.
# An entry Freefall cannot read is left out, and the file as you wrote it is kept as world.yaml.bad,
# or world.yaml.bad.2 and so on when there is one already.
"""


class _Loader(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
    has_repeated_names = False

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[object, object]:
        """The entries of a mapping, noting when a name in it repeats."""
        entries = super().construct_mapping(node, deep)
        self.has_repeated_names |= len(entries) < len(node.value)

        return entries


def is_enabled() -> bool:
    """Whether this caller may use the world: never a model or an external tool, else `FREEFALL_WORLD`
    for one run, else the shipped setting (data/fast.yaml: world.enabled)."""
    if not access.trusted():
        return False
    asked = environment.variable("WORLD")
    if asked is not None:
        return asked == "1"

    from ..fast import config

    return bool((config().get("world") or {}).get("enabled", False))


def load(path: str | None = None) -> World:
    """The stored world, empty when the file is missing, corrupt, too large or unsafe (a link, someone else's).

    Raises:
        PermissionError: The caller is a model or an external tool.
    """
    access.require_trusted()

    try:
        return _read(location(path))[0]
    except OSError:                          # nothing is known then, and a command goes on without it
        return World()


def save(world: World, path: str | None = None) -> None:
    """Replace the stored world."""
    update(lambda _: world, path)


def update(change: Callable[[World], World], path: str | None = None) -> World:
    """Read, change and write the world under an exclusive lock, and return it as it was stored.

    Args:
        change: Gives the new world from the stored one.
        path: The file, when it is not the user's own.

    Raises:
        OSError: The file is unsafe or another process holds it.
        PermissionError: The caller is a model or an external tool.
        ValueError: The new world is too large to store; the file is left as it was.
    """
    access.require_trusted()
    target = location(path)
    with exclusive(target):
        stored, is_whole = _read(target)
        changed, _ = codec.decode(codec.encode(change(stored)))
        if changed == stored:
            return stored

        content = serialized(changed)
        if not is_whole:
            damaged.keep(target, read_private(target, MAX_FILE_BYTES))
        write_private(target, content)

    return parsed(content)[0]                # parsed here, so the next command does not wait for it


def clear(path: str | None = None) -> int:
    """Delete the world and every file kept aside, and say how many apps, skills and requests it held."""
    access.require_trusted()
    target = location(path)
    with exclusive(target):
        world = load(target)
        for name in (target, *damaged.copies(target)):
            with suppress(FileNotFoundError):
                os.unlink(name)
        parsed.cache_clear()

    return len(world.apps) + len(world.skills) + len(world.requests)


def location(path: str | None = None) -> str:
    """Where the world is stored: the file that is given, else the one of the environment or the user's own."""
    return resolve_target(path or environment.variable("WORLD_FILE") or support.user_file(FILE_NAME))


def _read(target: str) -> tuple[World, bool]:
    check_folder(os.path.dirname(os.path.abspath(target)))
    refuse_unsafe_file(target)
    try:
        return parsed(read_private(target, MAX_FILE_BYTES))
    except FileNotFoundError:
        return World(), True


@lru_cache(maxsize=1)
def parsed(payload: bytes) -> tuple[World, bool]:
    """The world of a file, empty when it holds none, and whether every entry in it was valid."""
    try:
        document, is_whole = document_in(payload)
        world, is_valid = codec.decode(document)
    except ValueError:
        return World(), False

    return world, is_whole and is_valid


def document_in(payload: bytes) -> tuple[object, bool]:
    """What a file holds before it is checked, an empty document when it holds nothing, and whether that is all of
    it: of a name that is written twice in one place, only the last entry is read.

    Raises:
        ValueError: It is not YAML.
    """
    try:
        loader = _Loader(payload)
        document = loader.get_single_data()
    except yaml.YAMLError as error:
        raise ValueError("the file is not YAML") from error

    return {} if document is None else document, not loader.has_repeated_names


def serialized(world: World, header: str = HEADER) -> bytes:
    """A world as a file a person can read and edit.

    Raises:
        ValueError: It is too large to store.
    """
    text = header + yaml.dump(codec.encode(world), Dumper=getattr(yaml, "CSafeDumper", yaml.SafeDumper),
                              allow_unicode=True, sort_keys=False, width=ONE_LINE)
    content = text.encode("utf-8")
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("the world is too large to store")

    return content
