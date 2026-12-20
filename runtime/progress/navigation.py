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
