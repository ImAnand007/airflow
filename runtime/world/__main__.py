from __future__ import annotations

import argparse
import sys

from .exchange import read_shared, write_shared
from .schema import World


def main(argv: list[str] | None = None) -> int:
    """Run the command line of the learned skills, which only reads and writes local files."""
    parser = argparse.ArgumentParser(prog="python -m runtime.world",
                                     description="Share what Freefall has learned to do, with nothing about you in it.")
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export", help="write the skills that worked to a file")
    export.add_argument("file")
    export.add_argument("--app", help="only what was learned in this app: its name or its bundle id")
    commands.add_parser("import", help="add what a file shares to what is known").add_argument("file")
    parsed = parser.parse_args(argv)
    try:
        is_export = parsed.command == "export"
        return _print(write_shared(parsed.file, parsed.app) if is_export else read_shared(parsed.file))
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


def _print(shared: World) -> int:
    for name, skill in shared.skills.items():
        print(f"{skill.app}\t{name}")
    print(f"{len(shared.skills)} skills, {len(shared.requests)} requests, {len(shared.apps)} app maps")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
