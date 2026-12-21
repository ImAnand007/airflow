from __future__ import annotations

import argparse
import sys

from . import operations, store, transaction
from .schema import Scope, app_scope, fact_for, global_scope


def main(argv: list[str] | None = None) -> int:
    """Run the recall command line, which only reads and writes the local recall file."""
    parser = argparse.ArgumentParser(prog="python -m runtime.recall",
                                     description="Facts the user asked Freefall to remember.")
    commands = parser.add_subparsers(dest="command", required=True)
    list_command = commands.add_parser("list", help="print every stored fact")
    list_command.add_argument("--app", help="only facts of this app bundle id")
    update = commands.add_parser("update", help="store or replace one fact by key")
    update.add_argument("key")
    update.add_argument("value")
    update.add_argument("--app", help="store the fact for this app bundle id instead of globally")
    forget = commands.add_parser("forget", help="drop one fact by key")
    forget.add_argument("key")
    forget.add_argument("--app", help="the app bundle id of the fact")
    commands.add_parser("clear", help="drop every stored fact")
    parsed = parser.parse_args(argv)
    try:
        if parsed.command == "list":
            return _list(parsed.app)
        if parsed.command == "update":
            return _update(parsed.key, parsed.value, parsed.app)
        if parsed.command == "forget":
            return _forget(parsed.key, parsed.app)
        return _clear()
    except (OSError, ValueError) as error:
        return _report(error)


def _scope(app: str | None) -> Scope:
    return app_scope(app) if app is not None else global_scope()


def _list(app: str | None) -> int:
    scope = _scope(app) if app is not None else None
    for fact in operations.list_facts(store.load(), scope):
        print(f"{fact.scope.app or 'global'}\t{fact.key}\t{fact.value}")
    return 0


def _update(key: str, value: str, app: str | None) -> int:
    transaction.remember(fact_for(_scope(app), key, value))
    return 0


def _forget(key: str, app: str | None) -> int:
    return 0 if transaction.forget(_scope(app), key) else 1


def _clear() -> int:
    transaction.clear()
    return 0


def _report(error: Exception) -> int:
    print(f"error: {error}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
