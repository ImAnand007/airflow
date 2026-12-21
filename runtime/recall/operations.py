from __future__ import annotations

from . import clean
from .clean import normalize_key
from .limits import MAX_FACTS
from .relevance import relevant
from .schema import Fact, Scope, fact_for


def remember(facts: list[Fact], fact: Fact) -> list[Fact]:
    """The facts with the fact stored by key and scope; a later value replaces an earlier one.

    Args:
        facts: The current facts, never changed in place.
        fact: The fact to clean, validate and keep.

    Returns:
        A new list with the fact latest in storage order.

    Raises:
        ValueError: When a field is invalid, sensitive, or a new key passes the fact limit.
    """
    prepared = fact_for(fact.scope, fact.key, fact.value)
    kept = [existing for existing in facts if not _same_slot(existing, prepared)]
    if len(kept) >= MAX_FACTS:
        raise ValueError(f"recall holds at most {MAX_FACTS} facts")
    return [*kept, prepared]


def forget(facts: list[Fact], scope: Scope, key: str) -> list[Fact]:
    """The facts without the fact under the key in the scope."""
    wanted = normalize_key(key)
    if not wanted:
        raise ValueError("a fact needs a key")
    return [fact for fact in facts if not (fact.scope == scope and fact.key == wanted)]


def clear(facts: list[Fact], scope: Scope | None = None) -> list[Fact]:
    """No facts at all, or only the facts outside the scope."""
    if scope is None:
        return []
    return [fact for fact in facts if fact.scope != scope]


def retrieve(facts: list[Fact], scope: Scope, key: str) -> Fact | None:
    """The stored fact under the key in the scope, or None; the latest value wins."""
    wanted = normalize_key(key)
    if not wanted:
        return None
    return next((fact for fact in reversed(facts) if fact.scope == scope and fact.key == wanted), None)


def list_facts(facts: list[Fact], scope: Scope | None = None) -> list[Fact]:
    """Every fact in storage order, or only those in the scope."""
    if scope is None:
        return list(facts)
    return [fact for fact in facts if fact.scope == scope]


def recall(facts: list[Fact], command: str, scope: Scope) -> list[Fact]:
    """The bounded facts in the scope relevant to the command, newest and key matches first."""
    return relevant(facts, command, scope)


def render(fact: Fact) -> str:
    """One escaped prompt line for the fact, so untrusted fields stay plain data."""
    return f"{clean.escape_field(fact.key)}: {clean.escape_field(fact.value)}"


def _same_slot(existing: Fact, incoming: Fact) -> bool:
    return existing.scope == incoming.scope and existing.key == incoming.key
