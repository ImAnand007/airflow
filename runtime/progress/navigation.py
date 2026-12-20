from __future__ import annotations

from functools import cache
from itertools import product

from ..lang import available, document, fold

_NO_LANGUAGES: frozenset[str] = frozenset()


@cache
def _commands() -> dict[str, frozenset[str]]:
    languages_by_command: dict[str, set[str]] = {}
    for code in available():
        terms = document(code).get("list_navigation")
        if not terms:
            continue

        for action, destination in product(terms["actions"], terms["destinations"]):
            command = fold(f"{action} {destination}")
            languages_by_command.setdefault(command, set()).add(code)

    return {command: frozenset(codes) for command, codes in languages_by_command.items()}


def navigation_languages(command: str) -> frozenset[str]:
    """Match a normalized, complete navigation request without interpreting payloads."""
    return _commands().get(command, _NO_LANGUAGES)


@cache
def _apostrophes(code: str) -> tuple[str, ...]:
    terms = document(code).get("list_navigation") if code in available() else None
    if not terms:
        return ()

    return tuple(fold(action) for action in terms["actions"] if " '" in fold(action))


def quotation_source(command: str, code: str) -> str:
    """Keep a known action's apostrophe from opening or closing a quotation."""
    if " '" not in command:
        return command

    for action in _apostrophes(code):
        if command.startswith(action + " "):
            return action.replace("'", " ") + command[len(action):]

        quoted = "'" + action + " "
        command = command.replace(quoted, "'" + action.replace("'", " ") + " ")

    return command
