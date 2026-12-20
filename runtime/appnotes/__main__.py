from __future__ import annotations

import argparse
import sys

from . import collect, store
from .schema import AppNote


def main(argv: list[str] | None = None) -> int:
    """Run the app-notes command line, which only reads and writes the notes file."""
    parser = argparse.ArgumentParser(prog="python -m runtime.appnotes",
                                     description="Standing instructions the planner follows in one app.")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="keep one instruction for an app")
    add.add_argument("app")
    add.add_argument("text")
    commands.add_parser("list", help="print every stored instruction")
    remove = commands.add_parser("remove", help="drop every instruction of an app")
    remove.add_argument("app")
    commands.add_parser("clear", help="drop every stored instruction")
    parsed = parser.parse_args(argv)
    if parsed.command == "add":
        return _add(parsed.app, parsed.text)
    if parsed.command == "list":
        return _list()
    if parsed.command == "remove":
        return _remove(parsed.app)
    return _clear()


def _add(app: str, text: str) -> int:
    note = AppNote(bundle_id="", app_name=app, text=text)
    try:
        notes = store.load()
        store.save(collect.add(notes, note))
    except (OSError, ValueError) as error:
        return _report(error)
    return 0


def _list() -> int:
    try:
        notes = store.load()
    except OSError as error:
        return _report(error)
    for note in notes:
        print(f"{note.app_name}\t{note.text}")
    return 0


def _remove(app: str) -> int:
    try:
        notes = store.load()
        kept = collect.remove(notes, app)
        if len(kept) == len(notes):
            return 1
        store.save(kept)
    except OSError as error:
        return _report(error)
    return 0


def _clear() -> int:
    try:
        store.save([])
    except OSError as error:
        return _report(error)
    return 0


def _report(error: Exception) -> int:
    print(f"error: {error}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
