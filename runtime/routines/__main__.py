from __future__ import annotations

import argparse
import sys

from .schema import RoutineStep
from .store import RoutineStore


def main(argv: list[str] | None = None) -> int:
    """Run the routines command line, which only reads and writes the routines file."""
    parser = argparse.ArgumentParser(prog="python -m runtime.routines",
                                     description="Named tasks the user saved and can run again.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="print every saved routine")
    show = commands.add_parser("show", help="print the steps of one routine")
    show.add_argument("name")
    remove = commands.add_parser("remove", help="drop one routine")
    remove.add_argument("name")
    parsed = parser.parse_args(argv)
    if parsed.command == "list":
        return _list()
    if parsed.command == "show":
        return _show(parsed.name)
    return _remove(parsed.name)


def _list() -> int:
    try:
        routines = RoutineStore().items()
    except OSError as error:
        return _report(error)
    for routine in routines:
        print(f"{routine.name}\t{routine.app or routine.place}\t{len(routine.steps)}")
    return 0


def _show(name: str) -> int:
    try:
        routine = RoutineStore().get(name)
    except OSError as error:
        return _report(error)
    if routine is None:
        return 1
    for step in routine.steps:
        print(_step_text(step))
    return 0


def _remove(name: str) -> int:
    try:
        removed = RoutineStore().remove(name)
    except OSError as error:
        return _report(error)
    return 0 if removed else 1


def _step_text(step: RoutineStep) -> str:
    if step.is_handback():
        return "planner"
    if step.verb == "type":
        field = f" {step.target_role} {step.target_label}".rstrip()
        return f"type{field} word {step.ordinal}"
    if step.verb in ("key", "open_app", "open_url"):
        return f"{step.verb} {step.text}"
    return f"{step.verb} {step.role} {step.label}".rstrip()


def _report(error: Exception) -> int:
    print(f"error: {error}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
