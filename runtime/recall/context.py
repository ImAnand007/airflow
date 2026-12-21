from __future__ import annotations

from dataclasses import dataclass

from . import access, operations, store
from .enums import ScopeKind
from .references import Reference, attached_references, has_marker
from .schema import Fact, Scope

FENCE_TAG = "recall_data"
MAX_NOTE_CHARACTERS = 600


@dataclass(frozen=True)
class RecallRequest:
    """A task instruction, its exact app or global scope, and the caller's consent switch."""

    command: str
    scope: Scope
    is_enabled: bool = False
    path: str | None = None


def recall_note(request: RecallRequest) -> str:
    """The fenced note of facts the instruction explicitly asks to use, or "".

    Args:
        request: The instruction, the exact app bundle or global scope, whether this trusted
            planner caller allows saved facts, and an optional store path.

    Returns:
        A bounded fenced note when recall is enabled, the instruction carries one unambiguous
        explicit memory reference directly attached to one full key in scope; otherwise "".
    """
    if not access.trusted() or not request.is_enabled or not isinstance(request.command, str):
        return ""
    if not isinstance(request.scope, Scope):
        return ""
    if not has_marker(request.command):
        return ""

    facts = _load_facts(request.path)
    keys = {fact.key for fact in facts if _is_in_scope(fact, request.scope)}
    if not keys:
        return ""

    attachments = attached_references(request.command, keys)
    if len(attachments) != 1:
        return ""

    attachment = attachments[0]
    fact = _find_fact(facts, request.scope, attachment.key)
    if fact is None:
        return ""

    return _render_note(attachment.reference, fact)


def _is_in_scope(fact: Fact, scope: Scope) -> bool:
    if fact.scope == scope:
        return True
    return scope.kind is ScopeKind.APP and fact.scope.kind is ScopeKind.GLOBAL


def _find_fact(facts: list[Fact], scope: Scope, key: str) -> Fact | None:
    best: tuple[tuple[bool, int], Fact] | None = None
    for position, fact in enumerate(facts):
        if fact.key != key or not _is_in_scope(fact, scope):
            continue
        rank = (fact.scope == scope, position)
        if best is None or rank > best[0]:
            best = (rank, fact)
    return best[1] if best is not None else None


def _load_facts(path: str | None) -> list[Fact]:
    try:
        return store.load(path)
    except (OSError, ValueError):
        return []


def _render_note(reference: Reference, fact: Fact) -> str:
    header = f"{reference.lead}\n<{FENCE_TAG}>\n"
    footer = f"\n</{FENCE_TAG}>"
    budget = MAX_NOTE_CHARACTERS - len(header) - len(footer)
    line = operations.render(fact)
    if budget <= 0 or len(line) > budget:
        return ""
    return f"{header}{line}{footer}"
