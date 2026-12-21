from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ..executor import DONE, FAILED
from ..recall import operations, store, transaction
from ..recall.access import trusted
from ..recall.schema import fact_for, global_scope
from . import grammar, message, reply
from .enums import CommandKind
from .pack import load_pack
from .schema import Command
from .words import words

DRY_RUN = "dry_run"
_ACTION_TEMPLATES: dict[CommandKind, str] = {
    CommandKind.REMEMBER: 'remember "{key}"',
    CommandKind.EDIT: 'update "{key}"',
    CommandKind.FORGET: 'forget "{key}"',
    CommandKind.CLEAR: "clear memory",
}


@dataclass(frozen=True)
class MemoryConditions:
    is_dry_run: bool = False
    is_guide: bool = False
    is_stopped: bool = False


@dataclass(frozen=True)
class MemoryOutcome:
    handled: bool = False
    answer: str = ""
    action_line: str = ""
    status: str = ""
    changed: bool = False


def handle(text: str, language: str, conditions: MemoryConditions, *, path: str | None = None,
           is_trusted: Callable[[], bool] | None = None) -> MemoryOutcome:
    """Answer or apply one recollection utterance against the global facts, without a planner.

    Args:
        text: What the user said.
        language: The language whose phrases and reply are read.
        conditions: Dry-run, guide and stop state for this turn.
        path: Recall file to read or change, or None for the default.
        is_trusted: Whether the caller may change memory, or None for the local trust check.

    Returns:
        The handled outcome; an unreadable or malformed local store answers unavailable.
    """
    command = grammar.parse(text, language)
    if command is None:
        return _answer_unparsed(text, language, conditions)
    if conditions.is_stopped:
        return MemoryOutcome(handled=True)
    if not _is_trusted(is_trusted):
        return _answer(language, "refused")

    return _dispatch(command, language, conditions, path)


def _answer_unparsed(text: str, language: str, conditions: MemoryConditions) -> MemoryOutcome:
    if not grammar.is_explicit_memory(text, language):
        return MemoryOutcome()
    if conditions.is_stopped:
        return MemoryOutcome(handled=True)

    name = "refused" if _is_negated(text, language) else "invalid"

    return _answer(language, name)


def _dispatch(command: Command, language: str, conditions: MemoryConditions, path: str | None) -> MemoryOutcome:
    if command.kind is CommandKind.ASK:
        return _ask(command, language, path)
    if conditions.is_guide:
        return _answer(language, "refused")
    if conditions.is_dry_run:
        return MemoryOutcome(handled=True, answer=reply(command, language),
                             action_line=_action_line(command), status=DRY_RUN)

    return _mutate(command, language, path)


def _ask(command: Command, language: str, path: str | None) -> MemoryOutcome:
    try:
        stored = operations.retrieve(store.load(path), global_scope(), command.key)
    except ValueError:
        return _answer(language, "invalid")
    except OSError:
        return _answer(language, "unavailable")

    known_value = stored.value if stored is not None else None

    return MemoryOutcome(handled=True, answer=reply(command, language, known_value))


def _mutate(command: Command, language: str, path: str | None) -> MemoryOutcome:
    line = _action_line(command)
    try:
        changed = _apply(command, path)
    except ValueError:
        return _answer(language, "invalid")
    except OSError:
        return MemoryOutcome(handled=True, answer=message(language, "unavailable"),
                             action_line=line, status=FAILED)

    return MemoryOutcome(handled=True, answer=_mutation_reply(command, language, changed),
                         action_line=line, status=DONE, changed=changed)


def _mutation_reply(command: Command, language: str, changed: bool) -> str:
    if command.kind is CommandKind.FORGET and not changed:
        return message(language, "missing", key=command.key)
    return reply(command, language)


def _apply(command: Command, path: str | None) -> bool:
    scope = global_scope()
    if command.kind is CommandKind.FORGET:
        return transaction.forget(scope, command.key, path)
    if command.kind is CommandKind.CLEAR:
        return transaction.clear(scope, path)
    fact = fact_for(scope, command.key, command.value)
    transaction.remember(fact, path)
    return True


def _action_line(command: Command) -> str:
    template = _ACTION_TEMPLATES.get(command.kind, "")

    return template.format(key=command.key)


def _is_negated(text: str, language: str) -> bool:
    try:
        pack = load_pack(language)
    except ValueError:
        return False

    return pack is not None and any(token in pack.negations for token in words(text))


def _is_trusted(check: Callable[[], bool] | None) -> bool:
    checker = trusted if check is None else check
    try:
        return bool(checker())
    except Exception:  # noqa: BLE001  a trust check that fails cannot authorize a memory change
        return False


def _answer(language: str, name: str) -> MemoryOutcome:
    return MemoryOutcome(handled=True, answer=message(language, name))
