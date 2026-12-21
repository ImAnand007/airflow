from __future__ import annotations

import json

from .enums import ScopeKind
from .limits import MAX_FACTS
from .schema import Fact, Scope, app_scope, fact_for, global_scope

VERSION = 1
CORRUPT_FILE_ERROR = "corrupt recall file"
_DOCUMENT_KEYS = frozenset({"version", "facts"})
_ENTRY_KEYS = frozenset({"scope", "app", "key", "value"})
_REQUIRED_ENTRY_KEYS = frozenset({"scope", "key", "value"})


def encode(facts: list[Fact]) -> dict[str, object]:
    """The versioned JSON document for facts cleaned and guarded at write."""
    prepared = [fact_for(fact.scope, fact.key, fact.value) for fact in facts]
    return {"version": VERSION, "facts": [_as_dict(fact) for fact in prepared]}


def parse(text: str) -> list[Fact]:
    """The facts in a versioned JSON document, raising OSError when it is corrupt."""
    try:
        document = json.loads(text, object_pairs_hook=_unique_object)
    except ValueError as error:
        raise OSError(CORRUPT_FILE_ERROR) from error
    if not isinstance(document, dict) or set(document) != _DOCUMENT_KEYS:
        raise OSError(CORRUPT_FILE_ERROR)
    if type(document.get("version")) is not int or document.get("version") != VERSION:
        raise OSError(CORRUPT_FILE_ERROR)
    entries = document.get("facts")
    if not isinstance(entries, list) or len(entries) > MAX_FACTS:
        raise OSError(CORRUPT_FILE_ERROR)
    facts: list[Fact] = []
    for entry in entries:
        facts = _latest_wins(facts, _from_dict(entry))
    return facts


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _from_dict(entry: object) -> Fact:
    if not isinstance(entry, dict):
        raise OSError(CORRUPT_FILE_ERROR)
    keys = set(entry)
    if not _REQUIRED_ENTRY_KEYS <= keys or not keys <= _ENTRY_KEYS:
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
    if kind == ScopeKind.GLOBAL.value:
        if not isinstance(app, str) or app:
            raise OSError(CORRUPT_FILE_ERROR)
        return global_scope()
    if kind != ScopeKind.APP.value or not isinstance(app, str):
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
