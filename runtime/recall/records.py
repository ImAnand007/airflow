from __future__ import annotations

import json

from .enums import ScopeKind
from .limits import MAX_FACTS
from .schema import Fact, Scope, app_scope, fact_for, global_scope

VERSION = 1
CORRUPT_FILE_ERROR = "corrupt recall file"


def encode(facts: list[Fact]) -> dict[str, object]:
    """The versioned JSON document for already validated facts."""
    return {"version": VERSION, "facts": [_as_dict(fact) for fact in facts]}


def parse(text: str) -> list[Fact]:
    """The facts in a versioned JSON document, raising OSError when it is corrupt."""
    try:
        document = json.loads(text)
    except ValueError as error:
        raise OSError(CORRUPT_FILE_ERROR) from error
    if not isinstance(document, dict) or type(document.get("version")) is not int:
        raise OSError(CORRUPT_FILE_ERROR)
    if document.get("version") != VERSION:
        raise OSError(CORRUPT_FILE_ERROR)
    entries = document.get("facts")
    if not isinstance(entries, list) or len(entries) > MAX_FACTS:
        raise OSError(CORRUPT_FILE_ERROR)
    facts: list[Fact] = []
    for entry in entries:
        facts = _latest_wins(facts, _from_dict(entry))
    return facts


def _from_dict(entry: object) -> Fact:
    if not isinstance(entry, dict):
        raise OSError(CORRUPT_FILE_ERROR)
    scope = _scope_from_dict(entry.get("scope"), entry.get("app", ""))
    key = entry.get("key")
    value = entry.get("value")
    if not isinstance(key, str) or not isinstance(value, str):
        raise OSError(CORRUPT_FILE_ERROR)
    try:
        return fact_for(scope, key, value)
    except ValueError as error:
        raise OSError(CORRUPT_FILE_ERROR) from error


def _scope_from_dict(kind: object, app: object) -> Scope:
    if kind == ScopeKind.GLOBAL:
        if app not in ("", None):
            raise OSError(CORRUPT_FILE_ERROR)
        return global_scope()
    if kind != ScopeKind.APP or not isinstance(app, str):
        raise OSError(CORRUPT_FILE_ERROR)
    try:
        return app_scope(app)
    except ValueError as error:
        raise OSError(CORRUPT_FILE_ERROR) from error


def _latest_wins(facts: list[Fact], fact: Fact) -> list[Fact]:
    kept = [existing for existing in facts if (existing.scope, existing.key) != (fact.scope, fact.key)]
    return [*kept, fact]


def _as_dict(fact: Fact) -> dict[str, str]:
    return {"scope": fact.scope.kind.value, "app": fact.scope.app, "key": fact.key, "value": fact.value}
