from __future__ import annotations

import argparse
import platform
import sys
from collections.abc import Collection, Sequence
from dataclasses import replace

import yaml

from benchmark.shippable import UNFIT, flaws, problems
from runtime import me
from runtime.world import store
from runtime.world.schema import World
from runtime.world.share import bundle_of, exported
from runtime.world.shipped import interface, skills_of

HEADER = """\
# Skills that come with Freefall, in the format of world.yaml (documentation/MEMORY.md#skills-that-come-with-freefall).
# verified: where they were seen to work, as the languages the app was in and the version of macOS.
"""
DEFAULT_WINS = 3


def bundled(learned: World, app: str, wins: int) -> tuple[World, dict[str, str]]:
    """The part of a learned world that may ship for one app, and why each other skill of that app may not.

    Args:
        learned: What was learned on the Mac where the skills were tried.
        app: The app, by its name or its bundle id.
        wins: How many times a skill has to have worked.

    Raises:
        ValueError: Not exactly one app is known by this name.
    """
    bundle = bundle_of(app, learned)
    skills = {name: skill for name, skill in learned.skills.items() if skill.app == bundle}
    steady = {name: skill for name, skill in skills.items() if skill.wins >= wins}
    shared = _only(exported(replace(learned, skills=steady), bundle, tuple(me.profile().values())), steady)

    refused = {name: UNFIT if name in steady else f"it worked {skill.wins} times"
               for name, skill in skills.items() if name not in shared.skills} | flaws(shared)

    return _only(shared, skills.keys() - refused.keys()), refused


def written(world: World, interfaces: Sequence[str], macos: str) -> bytes:
    """The file that ships a world.

    Args:
        world: The skills of one app.
        interfaces: The languages the app was in when they worked.
        macos: The version they worked on.

    Raises:
        ValueError: It may not ship.
    """
    verified = {"verified": {"macos": macos, "interfaces": list(interfaces)}}
    payload = store.serialized(world, HEADER + yaml.safe_dump(verified, sort_keys=False))
    if found := problems(payload):
        raise ValueError("; ".join(found))

    return payload


def main(argv: Sequence[str] | None = None) -> int:
    """Turn a learned world.yaml into a file for data/world with the skills of one app. It only touches those files."""
    arguments = _arguments(argv)
    try:
        world, refused = bundled(_read(arguments.learned), arguments.app, arguments.wins)
        for name, reason in refused.items():
            print(f"left out\t{name}: {reason}")
        if not world.skills:
            raise ValueError("no skill of this app may ship")

        payload = written(world, arguments.interfaces, arguments.macos)
        with open(arguments.file, "xb") as file:
            file.write(payload)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    print("\n".join(f"kept\t{name}" for name in world.skills))
    return 0


def _read(path: str) -> World:
    with open(path, "rb") as file:
        learned, is_whole = store.parsed(file.read())
    if not is_whole:
        raise ValueError(f"{path} has an entry that cannot be read")

    return learned


def _only(world: World, names: Collection[str]) -> World:
    """A world with just these skills, and the requests that run one of them and nothing else."""
    skills = {name: skill for name, skill in world.skills.items() if name in names}
    requests = tuple(request for request in world.requests
                     if len(ran := skills_of(request)) == 1 and ran[0] in skills)

    return replace(world, skills=skills, requests=requests)


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m benchmark.bundle", description=main.__doc__)
    parser.add_argument("learned", help="the world.yaml that learned the skills")
    parser.add_argument("app", help="the app, by its name or its bundle id")
    parser.add_argument("file", help="the new file, such as data/world/finder.yaml")
    parser.add_argument("--wins", type=int, default=DEFAULT_WINS, help="how many times a skill has to have worked")
    parser.add_argument("--interfaces", nargs="+", default=[interface()], help="the languages the app was in")
    parser.add_argument("--macos", default=platform.mac_ver()[0], help="the version of macOS they worked on")

    return parser.parse_args(argv)


if __name__ == "__main__":
    raise SystemExit(main())
