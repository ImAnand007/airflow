from __future__ import annotations

from functools import cache
from itertools import product

from .. import negation
from ..lang import available, document, fold, load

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

    actions = _page_actions(code).union(fold(action) for action in terms["actions"])
    return tuple(action for action in actions if " '" in action)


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


@cache
def _page_actions(code: str) -> frozenset[str]:
    pack = document(code)
    terms = pack.get("list_navigation") or {}
    directed = pack.get("scroll", {}).get("down", ())
    phrases = [*terms.get("page_actions", ()), *(phrase for phrase in directed if " " in phrase)]
    return frozenset(fold(phrase) for phrase in phrases)


def is_forward_action(prefix: str, code: str, *, page: bool = False) -> bool:
    """Distinguish explicit scroll commands from general movement within a list."""
    action = prefix.strip().removesuffix(",").rstrip()
    if action in _page_actions(code):
        return True

    terms = document(code).get("list_navigation") or {}
    return not page and any(fold(verb) == action for verb in terms.get("actions", ()))


def is_destination(target: str, code: str) -> bool:
    """Reject a second instruction or ambiguous wording in a scroll destination."""
    if not target or negation.should_wait(target, code):
        return False

    if any(mark in target for mark in (",", ";", "!", "?", ". ")):
        return False

    return all(f" {fold(phrase)} " not in f" {target} " for phrase in load(code).fast["conjunctions"])
